import { open } from "node:fs/promises";
import path from "node:path";
import { Readable } from "node:stream";

const installer = "StruvoCivil-Setup-0.1.1-x64.exe";

// Use the same identity check as the workspace, without accepting the
// development API's anonymous fallback or sending credentials off this PC.
async function verifySession(request: Request): Promise<number> {
  const authorization = request.headers.get("authorization");
  if (!authorization || !/^Bearer [^\s,]+$/i.test(authorization)) return 401;

  try {
    const api = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8001";
    const base = api === "/local-api" && process.env.GEOAI_LOCAL_REVIEW === "true"
      ? `http://127.0.0.1:${process.env.GEOAI_LOCAL_API_PORT || "8001"}`
      : api;
    const url = new URL("/api/auth/me", base);
    if (!["127.0.0.1", "localhost"].includes(url.hostname) || !["http:", "https:"].includes(url.protocol)) {
      return 503;
    }
    const response = await fetch(url, {
      headers: { Authorization: authorization },
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    if (response.status === 401 || response.status === 403) return 401;
    if (!response.ok) return 503;
    const user = await response.json();
    return Number.isSafeInteger(user?.id) && user.id > 0 &&
      ["firebase", "legacy_jwt", "local_development"].includes(user.auth_mode) ? 200 : 401;
  } catch {
    return 503;
  }
}

// This preview uses the existing loopback Next dev server. Never take a
// filename from the request or put desktop/dist in the public asset tree.
export async function GET(request: Request) {
  const host = request.headers.get("host") ?? "";
  const site = request.headers.get("sec-fetch-site");
  if (
    process.env.NODE_ENV !== "development" ||
    !/^(?:127\.0\.0\.1|localhost)(?::\d{1,5})?$/i.test(host) ||
    (site && site !== "same-origin" && site !== "none")
  ) {
    return new Response(null, { status: 404 });
  }

  const status = await verifySession(request);
  if (status !== 200) {
    return Response.json({
      detail: status === 401 ? "Sign in to download StruvoCivil." : "Unable to verify your sign-in. Please try again.",
    }, { status, headers: { "Cache-Control": "no-store" } });
  }

  const filename = path.resolve(process.cwd(), "../desktop/dist", installer);
  const file = await open(filename, "r").catch(() => null);
  if (!file) {
    return new Response("The Windows installer is unavailable. Please return to StruvoCivil and try again later.", {
      status: 404,
      headers: { "Cache-Control": "no-store" },
    });
  }

  try {
    const { size } = await file.stat();
    const headers = {
      "Content-Type": "application/octet-stream",
      "Content-Disposition": `attachment; filename="${installer}"`,
      "Content-Length": String(size),
      "Cache-Control": "private, no-store",
      "Cross-Origin-Resource-Policy": "same-origin",
      "X-Content-Type-Options": "nosniff",
    };
    if (request.method === "HEAD") {
      await file.close();
      return new Response(null, { headers });
    }
    // The stream owns the handle and closes it on completion or cancellation.
    const body = Readable.toWeb(file.createReadStream(), { strategy: { highWaterMark: 1 } });
    return new Response(body as ReadableStream<Uint8Array>, { headers });
  } catch (error) {
    await file.close();
    throw error;
  }
}
