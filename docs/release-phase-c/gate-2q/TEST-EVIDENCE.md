# Gate 2Q offline test evidence

24 October 2026. **292 passed, one existing dependency deprecation warning.** No real metadata, Firebase, Google Cloud, credential lookup, sign-in or account operation occurred.

## Run and isolation

From the existing repository root, using the installed backend virtual environment:

`backend\.venv\Scripts\python.exe -B scripts\run_gate2p_checks.py --gate2q`

[focused-checks-final.log](focused-checks-final.log) is the final passing record (18.01 seconds). The shared Gate 2P harness now accepts this explicit argument, writes only to new retained Gate 2Q fixture directories, uses in-memory SQL, blocks normal dotenv/original data access, denies service sockets/DNS and permits only Windows asyncio's internal stdlib socketpair IPC. A 60-second faulthandler bound remains. No test launcher changes the parent environment/system PATH or starts a normal backend server. Original files were not used as synthetic inputs.

Earlier passing records: first run 287; challenge/replay addition 288; final markers/certificate-cache cases 292. They remain alongside final evidence. No failure was relabeled as real-service success.

## New managed coverage — 75 tests

- Default/independent opt-ins, auth enforcement, protected staging selection, exact project/account/service, missing numeric ID, key-file refusal and runtime markers. Invalid local policy causes no metadata/client initialization.
- Nineteen override cases: developer ADC/Cloud SDK/key selection, metadata host/root/IP, emulator, uppercase/lowercase HTTP proxies, ALL_PROXY/NO_PROXY, project/quota, client certificate/custom CA/netrc and Firebase JSON configuration.
- Wrong metadata project/project number/region/attached identity, missing service/outage and invalid Metadata-Flavor. Spoofed metadata header plus rejected Google signature cannot initialize a client.
- Official Google-proof verification call is checked for fresh audience and zero skew. Wrong signed email/subject/audience/issuer, false email_verified, future issue time, expired/nonfinite/boolean lifetime are rejected. Replaying a prior audience fails a new unpredictable challenge.
- Official Firebase SDK surface rejects forged/malformed/expired/revoked/disabled user tokens, verifier outage and wrong Firebase issuer. Valid tokens preserve check_revoked true/clock_skew_seconds zero and exact project.
- Eight concurrent verifications initialize one owned client, each with its own proof audience. A changed attached identity on a warm cache invokes no further Firebase user verification. Changed approved numeric context creates a different application binding; the prior credential cannot refresh. Config switches during verification reject the delayed result.
- Account switching returns distinct verified user identities without caching user claims. Existing global application collision is not adopted. Unreviewed/missing SDK interfaces or wrong SDK project fail closed.
- In-memory API fixture uses exact issuer/UID links and matching approval audit records. Unknown identity with another account's email/role/user-id cannot acquire access or create a user. Cross-owner project, private file and assistant-history requests are denied. Legacy/mock/development token paths remain unavailable. These direct synthetic route tests bypass full server startup only inside their fixture and do not qualify staging persistence.
- Development certificate cache now separates parsed same-project service principals; the same principal can reuse its own app, and managed mode adopts no certificate/global SDK cache.
- Transport tests deny arbitrary hosts, localhost metadata spoof targets, traversal/extra query, redirects, wrong flavor and oversized response bodies before credential use. Metadata destination is fixed, caller Authorization/Host are not forwarded, socket timeout and connection disposal are asserted.

## Installed official SDK compatibility, not genuine sign-in

Python **3.13.6**, firebase-admin **7.7.0**, google-auth **2.62.0**, requests **2.34.2**. No installation/upgrade.

One test constructs the actual installed public Admin `auth.Client` with a synthetic official metadata credential and checks the reviewed session-control interfaces without any refresh/request. It then disposes only that in-memory SDK app/session, not a cloud app/user/resource. Another exercises the installed official Compute Engine refresh against synthetic metadata responses and a mocked absent platform-agent-certificate helper. The caller's default transport/ADC discovery are forbidden; the refresh uses only the supplied pinned request and expected principal. This proves the local code/API shape, not actual Cloud Run metadata semantics, IAM scope or cryptographic/live authentication.

All genuine Google/Firebase identity outputs in acceptance-style cases are mocked. Mocking `verify_oauth2_token`/Firebase SDK results does not prove signatures, revocation service operation, provider configuration or cloud identity. Source uses official verifiers; real F01–F07 remain NOT RUN. The sole warning concerns the installed FastAPI/Starlette TestClient httpx deprecation; no package change was made.

The original 217 focused Gate 2P/auth/ownership/Phase B tests remain in the same run. No engineering suite, solver, paid provider, whole backup audit or broad frontend build was run. Frontend code is unchanged; Python sources were compiled without pyc output.

## Preservation and preview

[verification.json](verification.json) / [before](preservation-before.json) / [after](preservation-after.json): **33 selected fingerprints**, 29 unchanged, four selected source/test differences exactly matching the authorized edits. The new module/test and test-harness modification are listed separately in RESULTS; the bounded manifest is not a complete repository diff.

All three selected original database hashes, both Gate 2K fresh database hashes, three normal/preview launchers, selected engineering methods, identity resolver, main/startup infrastructure source outside the edited policy, frontend and proxy files match. Original DBs were hashed as files, not opened for SQL. No original CAD/engineering artifact was read, copied or changed. Identical fresh-store hashes preserve Gate 2P's 62+1 empty-table/zero-private-file baseline; no repeat count/backup audit.

Read-only live **local preview only**: homepage 200/branding, inactive Firebase auth config 200 and empty projects 200 through the existing same-origin proxy. [preview-status.json](preview-status.json). No normal service restart/cutover or project/file/download/accounting request. This verifies reachability and disabled state, not visual GPU or genuine Firebase behavior.
