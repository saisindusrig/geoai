"""Local project-agent state and dispatch for the private desktop engine."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session

from app.core.project_access import require_project_access
from app.core.security import get_current_user_id
from app.db.session import get_db
from app.services.assistant.conversations import reject_secrets
from app.services.assistant import project_agent as agent
from app.services.assistant.workspace_tools import WorkspaceRejected
from app.services.design.opensees_benchmark import digest


class Start(agent.Contract):
    prompt: str = Field(min_length=1, max_length=4000)
    revision_id: int = Field(gt=0)
    previous_id: str | None = Field(default=None, max_length=36)


class Failure(agent.Contract):
    kind: str = Field(pattern="^(offline|credential|rejected)$")


ACTIVE = ("planning", "running")
FAILURES = {
    "offline": "The managed planner could not be reached. Try again when online.",
    "credential": "Set a managed AI access token in Settings to run this task.",
    "rejected": "The managed planner rejected the task or is unavailable. Check availability and retry manually.",
}


def create_router(database: Path):
    router = APIRouter(prefix="/api/desktop/project-agent")

    @contextmanager
    def store():
        with closing(sqlite3.connect(database, timeout=10)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                yield connection

    def public_state(task):
        return {key: value for key, value in task.items() if key not in {"steps", "cloud"}}

    def write(connection, task):
        connection.execute(
            "UPDATE desktop_agent_runs SET status=?, payload=? WHERE id=?",
            (task["status"], json.dumps(task, allow_nan=False), task["id"]),
        )

    def load(connection, project_id, run_id):
        row = connection.execute(
            "SELECT payload FROM desktop_agent_runs WHERE project_id=? AND id=?", (project_id, run_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Project task not found.")
        return json.loads(row[0])

    def allowed(connection, project_id):
        return connection.execute("SELECT 1 FROM desktop_agent_consent WHERE project_id=?", (project_id,)).fetchone() is not None

    def end(task, status, message):
        task.update(status=status, message=message)
        task.pop("cloud", None)

    def require_active(connection, project_id, run_id, status):
        task = load(connection, project_id, run_id)
        if not allowed(connection, project_id) or task["status"] != status:
            raise HTTPException(409, "Project task is stopped or cloud permission has changed.")
        return task

    with store() as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS desktop_agent_consent (project_id INTEGER PRIMARY KEY)")
        connection.execute("""CREATE TABLE IF NOT EXISTS desktop_agent_runs (
            id TEXT PRIMARY KEY, project_id INTEGER NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL
        )""")
        connection.execute("""CREATE UNIQUE INDEX IF NOT EXISTS desktop_agent_active
            ON desktop_agent_runs(project_id) WHERE status IN ('planning','running')""")
        for row in connection.execute("SELECT payload FROM desktop_agent_runs WHERE status IN ('planning','running')"):
            task = json.loads(row[0])
            end(task, "interrupted", "StruvoCivil closed during this task. Retry against the current saved revision.")
            write(connection, task)

    @router.get("/{project_id}")
    def state(project_id: int, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            rows = connection.execute("""SELECT payload FROM desktop_agent_runs
                WHERE project_id=? ORDER BY rowid DESC LIMIT 20""", (project_id,)).fetchall()
            return {"consent": allowed(connection, project_id), "runs": [public_state(json.loads(row[0])) for row in reversed(rows)]}

    @router.put("/{project_id}/consent")
    def grant(project_id: int, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            connection.execute("INSERT OR IGNORE INTO desktop_agent_consent VALUES (?)", (project_id,))
        return {"consent": True}

    @router.delete("/{project_id}/consent")
    def revoke(project_id: int, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            connection.execute("DELETE FROM desktop_agent_consent WHERE project_id=?", (project_id,))
            row = connection.execute("""SELECT payload FROM desktop_agent_runs
                WHERE project_id=? AND status IN ('planning','running')""", (project_id,)).fetchone()
            if row:
                task = json.loads(row[0])
                end(task, "stopped", "Cloud permission revoked.")
                write(connection, task)
        return {"consent": False}

    @router.post("/{project_id}/runs", status_code=201)
    def start(project_id: int, payload: Start, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        reject_secrets(payload.prompt)
        if not payload.prompt.strip():
            raise HTTPException(422, "Enter a project task.")
        try:
            revision = agent.read_revision(db, project_id, payload.revision_id)
        except WorkspaceRejected as error:
            raise HTTPException(409, str(error)) from None
        with store() as connection:
            if not allowed(connection, project_id):
                raise HTTPException(403, "Allow cloud planning for this project first.")
            if connection.execute("""SELECT 1 FROM desktop_agent_runs
                    WHERE project_id=? AND status IN ('planning','running')""", (project_id,)).fetchone():
                raise HTTPException(409, "A task is already running for this project.")
            follow_up = None
            if payload.previous_id:
                prior = load(connection, project_id, payload.previous_id)
                if prior["revisionId"] == revision.id:
                    follow_up = agent.FollowUp(
                        previous_prompt=prior["prompt"][:2000],
                        question=prior["message"] if prior["status"] == "needs_input" else None,
                        previous_tools=[agent.Receipt(tool=item["tool"], available=item["ok"]) for item in prior["results"]],
                    )
            run_id = str(uuid4())
            cloud = agent.PlannerRequest(
                request_id=run_id, prompt=payload.prompt.strip(),
                component_counts=agent.component_counts(revision.document_json), follow_up=follow_up,
            )
            task = {
                "id": run_id, "revisionId": revision.id, "prompt": cloud.prompt,
                "status": "planning", "message": "Preparing a plan.", "plan": [], "results": [],
                "previousId": payload.previous_id, "createdAt": datetime.now(timezone.utc).isoformat(),
                "cloud": cloud.model_dump(mode="json"),
            }
            connection.execute("INSERT INTO desktop_agent_runs VALUES (?,?,?,?)",
                               (run_id, project_id, task["status"], json.dumps(task)))
        return public_state(task)

    @router.post("/{project_id}/runs/{run_id}/stop")
    def stop(project_id: int, run_id: str, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = load(connection, project_id, run_id)
            if task["status"] in ACTIVE:
                end(task, "stopped", "Stopped. Completed results are still available.")
                write(connection, task)
        return public_state(task)

    @router.get("/{project_id}/runs/{run_id}/preview")
    def preview(project_id: int, run_id: str, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = load(connection, project_id, run_id)
        for index, result in enumerate(task["results"]):
            if result["ok"] and result["tool"].startswith("prepare_"):
                try:
                    step = agent.Step.model_validate(task["steps"][index])
                    command = agent.execute(step, db, owner, project_id, task["revisionId"])
                except (ValueError, TypeError, KeyError) as error:
                    raise HTTPException(409, "The preview source or saved revision changed.") from error
                if command["actionId"] != result["data"]["actionId"]:
                    raise HTTPException(409, "The preview no longer matches its saved source.")
                return {**command, "agentRunId": run_id,
                        "actionId": digest({"sourceActionId": command["actionId"], "runId": run_id})}
        raise HTTPException(404, "This task has no saved preview.")

    # Electron's protocol handler blocks renderer access to these routes.
    @router.get("/internal/{project_id}/{run_id}/request")
    def cloud_request(project_id: int, run_id: str, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = require_active(connection, project_id, run_id, "planning")
            try:
                agent.read_revision(db, project_id, task["revisionId"])
            except WorkspaceRejected as error:
                raise HTTPException(409, str(error)) from None
            return task["cloud"]

    @router.post("/internal/{project_id}/{run_id}/plan")
    def save_plan(project_id: int, run_id: str, plan: agent.Plan, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = require_active(connection, project_id, run_id, "planning")
            try:
                agent.read_revision(db, project_id, task["revisionId"])
                for step in plan.steps:
                    agent.checked_arguments(step, project_id, task["revisionId"])
            except (ValueError, TypeError):
                end(task, "failed", "The plan was invalid or the source revision changed. Start a new task.")
            else:
                task.pop("cloud", None)
                if plan.question:
                    end(task, "needs_input", plan.question)
                else:
                    task.update(status="running", plan=[agent.LABELS[step.tool] for step in plan.steps],
                                steps=[step.model_dump() for step in plan.steps], message="Running saved-model tools.")
            write(connection, task)
            return {"continue": task["status"] == "running"}

    @router.post("/internal/{project_id}/{run_id}/advance")
    def advance(project_id: int, run_id: str, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = require_active(connection, project_id, run_id, "running")
        index = len(task["results"])
        step = agent.Step.model_validate(task["steps"][index])
        try:
            data = agent.execute(step, db, owner, project_id, task["revisionId"])
            if len(json.dumps(data, allow_nan=False)) > 64_000:
                raise WorkspaceRejected("Saved evidence is too large for this view. Open the source result in Analyze.")
            receipt = {"tool": step.tool, "ok": True, "data": data}
        except WorkspaceRejected as error:
            receipt = {"tool": step.tool, "ok": False, "error": str(error)}
        except (ValidationError, ValueError, TypeError, KeyError, HTTPException):
            receipt = {"tool": step.tool, "ok": False, "error": "The local tool rejected this request. Review saved inputs."}
        with store() as connection:
            task = require_active(connection, project_id, run_id, "running")
            if len(task["results"]) != index:
                raise HTTPException(409, "This step was already recorded.")
            task["results"].append(receipt)
            try:
                db.expire_all()
                agent.read_revision(db, project_id, task["revisionId"])
            except WorkspaceRejected:
                end(task, "failed", "The saved revision changed while the task was running. Start a new task.")
            else:
                if len(task["results"]) == len(task["steps"]):
                    end(task, "completed", "Review the saved evidence and any missing inputs below.")
            write(connection, task)
            return {"continue": task["status"] == "running"}

    @router.post("/internal/{project_id}/{run_id}/fail")
    def fail(project_id: int, run_id: str, failure: Failure, db: Session = Depends(get_db), owner: int = Depends(get_current_user_id)):
        require_project_access(db, project_id, owner, min_role="owner")
        with store() as connection:
            task = load(connection, project_id, run_id)
            if task["status"] in ACTIVE:
                end(task, "failed", FAILURES[failure.kind])
                write(connection, task)
        return public_state(task)

    return router
