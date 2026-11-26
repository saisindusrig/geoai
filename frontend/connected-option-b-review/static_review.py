"""Standalone guarded AST inspection only; never import proposed/app modules.

Invoke only with the previously admitted Python interpreter and -I -S -B.
No SQL/HTTP/SDK/helper execution, fixture creation or application imports.
"""
import sys

if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("ISOLATED_NO_SITE_NO_BYTECODE_REQUIRED")

ROOT = "D:/layout project/frontend/connected-option-b-review/"
INPUTS = tuple(ROOT + name for name in ("bootstrap.proposed.py", "identity.proposed.py", "static_review.py"))
ALLOWED = frozenset(p.lower() for p in INPUTS)
BASE = sys.base_prefix.replace("\\", "/").lower().rstrip("/")


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "sqlite3.", "os.spawn", "os.exec")) or event in {"os.system", "os.startfile", "ctypes.dlopen"}:
        raise RuntimeError("STATIC_CHECK_NETWORK_DATABASE_CHILD_FORBIDDEN")
    if event == "import" and str(args[0]).split(".")[0] in {"app", "dotenv", "sqlalchemy", "firebase_admin", "httpx", "psycopg", "psycopg2"}:
        raise RuntimeError("STATIC_CHECK_APPLICATION_DRIVER_IMPORT_FORBIDDEN")
    if event == "open":
        if not isinstance(args[0], str):
            raise RuntimeError("STATIC_CHECK_DESCRIPTOR_FORBIDDEN")
        p = args[0].replace("\\", "/").lower()
        if "/../" in p or any(part.startswith(".env") for part in p.split("/")) or any(x in p for x in (".db", ".sqlite", ".dwg", ".dxf", ".ifc")):
            raise RuntimeError("STATIC_CHECK_PROTECTED_INPUT_FORBIDDEN")
        if p not in ALLOWED and not p.startswith((BASE + "/lib/", BASE + "/dlls/")):
            raise RuntimeError("STATIC_CHECK_NONALLOWLISTED_FILE_FORBIDDEN")
        if (isinstance(args[1], str) and any(c in args[1] for c in "wa+")) or (len(args) > 2 and isinstance(args[2], int) and args[2] & (1 | 2 | 64 | 512 | 1024)):
            raise RuntimeError("STATIC_CHECK_WRITES_FORBIDDEN")
sys.addaudithook(audit)
# The admitted stdlib AST loader creates an internal namedtuple via eval. Load
# it with file/network/driver/child denials already active, before installing
# the stricter no-proposed-code-execution hook. -I -S excludes project/site code.
import ast


def reject_execution(event, args):
    if event == "exec":
        name = args[0].co_filename.replace("\\", "/").lower()
        if not (name.startswith(BASE + "/lib/") or name.startswith("<frozen ")):
            raise RuntimeError("STATIC_CHECK_PROPOSED_CODE_EXECUTION_FORBIDDEN")


sys.addaudithook(reject_execution)

for filename in INPUTS:
    with open(filename, encoding="utf-8") as stream:
        tree = ast.parse(stream.read(), filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("app"):
            raise RuntimeError("PROPOSAL_APPLICATION_IMPORT_FORBIDDEN")
        if isinstance(node, ast.Import) and any(n.name.startswith("app") for n in node.names):
            raise RuntimeError("PROPOSAL_APPLICATION_IMPORT_FORBIDDEN")
    name = filename.rsplit("/", 1)[-1]
    scope = "static checker running; proposal code not executed" if name == "static_review.py" else "not imported/executed"
    print(name + ": AST PASS; " + scope)
print("Two proposal ASTs and this static checker parsed; no application/database/runtime acceptance.")
