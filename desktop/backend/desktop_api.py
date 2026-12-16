"""Private loopback entry point for the StruvoCivil desktop process."""

import asyncio
import hmac
import os
from pathlib import Path
import re
import socket
import sys
import threading


ORIGIN = b"https://desktop.struvocivil.invalid"


class LoopbackGuard:
    def __init__(self, app, token: str, port: int):
        self.app = app
        self.token = token.encode("ascii")
        self.host = f"127.0.0.1:{port}".encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})
        headers = scope["headers"]
        tokens = [v for k, v in headers if k == b"x-struvo-launch-token"]
        agent_tokens = [v for k, v in headers if k == b"x-struvo-agent-token"]
        origins = [v for k, v in headers if k == b"origin"]
        hosts = [v for k, v in headers if k == b"host"]
        if (
            scope.get("client", (None,))[0] != "127.0.0.1"
            or hosts != [self.host]
            or origins != [ORIGIN]
            or len(tokens) != 1
            or not hmac.compare_digest(tokens[0], self.token)
            or (scope["path"].startswith("/api/desktop/project-agent/internal/")
                and (len(agent_tokens) != 1 or not hmac.compare_digest(agent_tokens[0], self.token)))
        ):
            await send({
                "type": "http.response.start", "status": 403,
                "headers": [(b"cache-control", b"no-store"), (b"content-type", b"application/json")],
            })
            return await send({"type": "http.response.body", "body": b'{"detail":"Forbidden"}'})
        # Keep the launch secret out of route dependencies and request logging.
        scope = {**scope, "headers": [(k, v) for k, v in headers
                 if k not in {b"x-struvo-launch-token", b"x-struvo-agent-token"}]}
        return await self.app(scope, receive, send)


def main():
    token = os.environ.pop("STRUVO_LAUNCH_TOKEN", "")
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise SystemExit("A valid desktop launch secret is required.")
    root = Path(os.environ.pop("STRUVO_DATA_DIR", "")).resolve()
    if not root.is_dir() or not (root / ".desktop-data").is_file():
        raise SystemExit("A desktop data directory is required.")
    # Electron supplies a stripped child environment. The staged Settings
    # instance also disables dotenv and file secret discovery.
    os.environ.update({
        "ENVIRONMENT": "development",
        "DATABASE_URL": f"sqlite:///{(root / 'geoai_local.db').as_posix()}",
        "LOCAL_STORAGE_DIR": str(root / "files"),
        "ASSISTANT_HISTORY_DB": str(root / "assistant.sqlite"),
        "APP_SECRET": token,
        "DEV_MOCK_USER_ROLE": "admin",
        "NEXT_PUBLIC_APP_URL": ORIGIN.decode(),
        "AI_PROVIDER": "mock",
        "AUTH_REQUIRE_JWT": "false",
        "FIREBASE_AUTH_ENABLED": "false",
        "USE_ARQ_WORKER": "false",
        "AWS_EC2_METADATA_DISABLED": "true",
        "GEOAI_OFFLINE_PLATFORM_DEMO": "true",
        "RATE_LIMITING_ENABLED": "false",
    })
    from app.main import app
    from app.api.routes.desktop_project_agent import create_router
    import uvicorn

    app.include_router(create_router(root / "geoai_local.db"))
    app.docs_url = app.redoc_url = app.openapi_url = None
    app.router.routes[:] = [route for route in app.router.routes
                            if getattr(route, "name", "") not in
                            {"openapi", "swagger_ui_html", "swagger_ui_redirect", "redoc_html"}]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.setblocking(False)
        port = listener.getsockname()[1]
        protected = LoopbackGuard(app, token, port)
        config = uvicorn.Config(protected, host="127.0.0.1", port=port, loop="asyncio", http="h11",
                                ws="none", proxy_headers=False, server_header=False,
                                access_log=False, timeout_graceful_shutdown=6, log_level="warning")
        server = uvicorn.Server(config)

        def watch_parent():
            # The pipe closes on normal quit and if the parent dies unexpectedly.
            sys.stdin.buffer.read(1)
            server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()

        async def serve():
            task = asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started and not task.done():
                await asyncio.sleep(0.025)
            if server.started:
                print(f"STRUVO_READY {port}", flush=True)
            await task

        try:
            asyncio.run(serve())
        finally:
            from app.db.session import engine
            engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--catalog-worker"]:
        from app.services.design.catalog_worker import main as worker_main
        worker_main()
    else:
        main()
