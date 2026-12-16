# StruvoCivil for Windows

The desktop build stages a copy of the existing engineering workspace and FastAPI engine. Local projects and generated files live beneath `%APPDATA%\StruvoCivil`. The engine binds directly to an OS-assigned IPv4 loopback port and shuts down when Electron closes its parent pipe. The renderer accesses the engine through Electron’s private HTTPS origin. Electron keeps the per-launch credential in the main process and passes it to the engine in its child environment.

## Build and run on Windows x64

Use Node.js 24 and CPython 3.12 x64. The following assumes that the `uv` CLI is on PATH. Nuitka downloads its MinGW toolchain on the first build. On a machine with Visual Studio Build Tools, run `.\scripts\build-backend.ps1 -Compiler msvc` to select MSVC.

```powershell
cd desktop
npm ci
uv venv .build/python --python 3.12
uv pip install --python .build/python/Scripts/python.exe -r ../backend/requirements.txt nuitka==4.1.2 ordered-set zstandard
npm run build:workspace
npm run dev
```

After editing the website sources locally, re-run `npm run build:workspace` to refresh the desktop workspace. `npm run dev` refreshes the staged backend and uses the development Python environment. To check the loopback guard and persisted projects, run `node scripts/test-backend.cjs` after staging. To create, rename, and reopen a project in Electron against disposable AppData, run `node scripts/test-desktop.cjs`.

## Package

```powershell
npm run build:backend
node scripts/test-backend.cjs --compiled
node scripts/test-desktop.cjs --compiled
npm run installer:win
npm run store:win
```

The signing configuration is supplied separately. The NSIS installer lands in `dist/StruvoCivil-Setup-0.1.1-x64.exe`. For a Store submission set `STRUVO_STORE_IDENTITY` and `STRUVO_STORE_PUBLISHER` to the Partner Center values before building the MSIX. The default values produce the local package identity. The Store performs distribution signing. Direct MSIX sideloading requires a trusted signature.

The default release compiles the entire StruvoCivil application package into a native Nuitka extension and bundles a restricted CPython runtime with its third-party dependencies. StruvoCivil's compiler and calculation modules ship inside the extension. The packager rejects StruvoCivil Python source or bytecode, dotenv files, project databases, and signing keys. To compile the Python dependencies with Nuitka as well, use `.\scripts\build-backend.ps1 -Standalone`.

Managed AI accepts a StruvoCivil account access token in **Settings → API keys**. Electron stores the encrypted token in Windows AppData and uses it for text-only dashboard assistant calls to `struvocivil-api`. The workspace uses its existing offline engine for local project calculations. Paid map layers require separate service integration. Basemap access is limited to the desktop app’s configured public providers.

In a project's workspace, open **StruvoCivil Assistant** and enable cloud planning for that project. The managed service must serve `POST /api/assistant/project-plan` and have inference enabled. The service receives task text and limited context described in the permission prompt. The desktop app executes engineering tools locally and stores their results in the project database. Revoke permission in the Assistant panel to stop an active task and block subsequent planning requests. Open a geometry preview in the existing editor to review it before applying and saving.
