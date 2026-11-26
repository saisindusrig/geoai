# Current execution evidence

24 October 2026. Commands were run sequentially with installed tools. No package installation, normal launcher, live provider or solver execution. Logs from failed attempts are retained rather than relabeled as passes.

## Backend — 57 PASS

From repository root:

`backend\.venv\Scripts\python.exe -B docs\release-phase-c\master-completion\run_checks.py`

Final [backend-final-3.log](backend-final-3.log):57 tests,0.110s, OK. This is unittest source-level execution, not the old337-test harness or full FastAPI startup. Current synthetic JSON is retained in `disposable/beam.json` and `disposable/demand.json`.

The runner installs the standalone isolation audit before application/test imports, forbids all SQLite connections and driver/startup/solver access, and replaces SQLAlchemy engine construction with rejection. It permits only installed libraries and application Python source, not database/environment/CAD/private-result data. Writes are confined to this directory’s disposable workspace; network and child creation remain denied. The explicit self-test tries memory SQLite and an engine constructor and confirms both reject before opening a database.

Existing Gates2U/2V/2W pure tests were reused; the obsolete Gate2V permissive saved-reference fixture is intentionally excluded because Gate2W rejects it. Current new regressions are in `test_local_contracts.py` and `test_boundaries.py`. Direct route tests extract method bodies with mocked authorization/source context; identity tests use SQL expression metadata/mock results. Neither constitutes actual DB ownership, HTTP stack, SDK signature or infrastructure acceptance.

Initial [backend-checks.log](backend-checks.log) stopped at SQLAlchemy’s Windows hostname probe. [backend-checks-2.log](backend-checks-2.log) stopped at installed metadata reading. No socket exception was added: process-local architecture and installed-library resource handling resolved those bootstrap issues. Subsequent43/53-test runs and the final57-test run are retained separately. No broad incident-associated test runner was rerun.

## Frontend — 78 PASS

From `frontend`, using the explicit portable Node24.22.1 executable:

```powershell
$env:NODE_OPTIONS='--require="D:/layout project/docs/release-phase-c/master-completion/frontend-guard.cjs"'
$env:STRUVO_FIREBASE_TEMPLATE_FIXTURE='D:/layout project/docs/release-phase-c/master-completion/disposable/synthetic-firebase-template.txt'
& '..\.local-tooling\node-24.22.1-validation\runtime\node-v24.22.1-win-x64\node.exe' node_modules/vitest/vitest.mjs run --config ../docs/release-phase-c/master-completion/vitest.config.mjs --configLoader=native
```

[frontend-checks-4.log](frontend-checks-4.log):10 test files,78 tests passed,11.59s. Firebase modules/API requests are mocked and template values are placeholders. No genuine user, Console configuration, Firebase API, Analytics or account service was used.

Files: `firebase-session`27, `BeamFlexurePanel`12, `LoginPageInner`10, `firebase-staging-config`13, `ISFlexureEvidence`5, `api-file-security`3, `firebase-auth`4, `useProjectData.session`1, `api-transport`2, `api-auth-redirect`1. jsdom emitted one document-navigation limitation warning; no real browser-navigation assertion is inferred.

Earlier logs: native child creation was denied; the in-process transform initially still encountered Vite NODE_ENV replacement and denied old fixture imports. The final test-only configuration uses TypeScript transpileModule, an AST NODE_ENV test literal and newly generated exact synthetic fixtures. `net use` probing receives a simulated error; it never launches. Normal Vite/Next/package scripts are unchanged. This custom harness is explicitly **not production compiler qualification**.

## TypeScript and lint

With the same process-only guard, explicit Node executable and frontend cwd:

- `node_modules/typescript/bin/tsc --noEmit --incremental false`: **incomplete**, exit2. [typescript.log](typescript.log) records denied historical JSON fixtures outside the allowlist and resulting type errors. No fixture broadening/private data access was used to force this to pass.
- `node_modules/typescript/bin/tsc --project ../docs/release-phase-c/master-completion/tsconfig.scoped.json --noEmit --incremental false`: **PASS**, exit0, [typescript-scoped.log](typescript-scoped.log), empty diagnostic output. Covers application/components/lib/hooks; excludes historical fixture-dependent test/e2e files. Existing generated Next type declarations are historical, not fresh generation.
- `node_modules/eslint/bin/eslint.js components/model-editor/BeamFlexurePanel.tsx components/model-editor/BeamFlexurePanel.test.tsx lib/firebase-auth.ts lib/firebase-session.test.tsx app/login/LoginPageInner.tsx --max-warnings 0`: **PASS**, exit0, [eslint.log](eslint.log), empty diagnostic output.

No frontend application source changed. Scoped checks supplement the current synthetic component/session regressions; they do not establish whole-site end-to-end acceptance.

## Explicitly not executed

Full engineering/337-test suites; live PostgreSQL/Alembic initialization; original/fresh database queries; Redis/GCS/cloud IAM; managed metadata; real Firebase F01–F07; recovery emails; browser/GPU/desktop/mobile acceptance; native production build; AI or structural solvers. Native build/browser process-tree isolation was not established, so those affected tests were stopped/left unrun instead of weakening original-data restrictions. No new screenshot/build claim is made.

## Preservation

Before/after35 selected non-data source and launcher hashes:33 identical; intended `readiness.py` and `beam_demand.py` differences only. [preservation-comparison.json](preservation-comparison.json). No application database, CAD/private result, credential or environment file was fingerprinted. No new row-count or whole-original-data-integrity proof; historical fresh-store/engineering manifests and the unresolved incident remain explicitly qualified.

