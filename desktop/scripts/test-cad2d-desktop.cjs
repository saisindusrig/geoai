const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { EventEmitter } = require('node:events');
const fs = require('node:fs');
const http = require('node:http');
const Module = require('node:module');
const os = require('node:os');
const path = require('node:path');

const desktop = path.resolve(__dirname, '..');

function checkSyntax() {
  for (const dir of ['shell', 'scripts']) {
    const fullDir = path.join(desktop, dir);
    for (const entry of fs.readdirSync(fullDir)) {
      if (!entry.endsWith('.cjs')) continue;
      execFileSync(process.execPath, ['--check', path.join(fullDir, entry)], { stdio: 'pipe' });
    }
  }
}

function checkPackagers() {
  const repoRoot = path.resolve(desktop, '..');
  const fontsDir = path.join(repoRoot, 'backend/app/services/exports/assets/fonts');
  const manifestPath = path.join(fontsDir, 'manifest.json');
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const manifestFonts = (manifest.fonts || []).map(entry => entry.filename);
  assert.equal(manifestFonts.length, 26, 'Expected 26 SIL OFL TTF entries in backend fonts manifest.json');
  for (const filename of ['manifest.json', ...manifestFonts]) {
    assert.ok(fs.existsSync(path.join(fontsDir, filename)), `Missing backend font asset ${filename}`);
  }

  const stageBackend = fs.readFileSync(path.join(desktop, 'scripts/stage-backend.cjs'), 'utf8');
  assert.ok(stageBackend.includes("'Osifont.ttf'"), 'stage-backend.cjs must whitelist Osifont.ttf');
  assert.ok(stageBackend.includes("'manifest.json'"), 'stage-backend.cjs must whitelist manifest.json');
  for (const filename of manifestFonts) {
    assert.ok(stageBackend.includes(`'${filename}'`), `stage-backend.cjs must whitelist ${filename}`);
  }

  const stagePortable = fs.readFileSync(path.join(desktop, 'scripts/stage-portable-backend.cjs'), 'utf8');
  assert.ok(
    stagePortable.includes('services/exports/assets/fonts/Osifont.ttf'),
    'stage-portable-backend.cjs must conditionally whitelist Osifont.ttf',
  );
  assert.ok(
    stagePortable.includes('services/exports/assets/fonts/manifest.json'),
    'stage-portable-backend.cjs must whitelist services/exports/assets/fonts/manifest.json',
  );
  for (const filename of manifestFonts) {
    assert.ok(
      stagePortable.includes(`services/exports/assets/fonts/${filename}`),
      `stage-portable-backend.cjs must whitelist services/exports/assets/fonts/${filename}`,
    );
  }

  const buildPs1 = fs.readFileSync(path.join(desktop, 'scripts/build-backend.ps1'), 'utf8');
  assert.ok(buildPs1.includes('"Osifont.ttf"'), 'build-backend.ps1 must whitelist Osifont.ttf for Nuitka standalone builds');
  assert.ok(buildPs1.includes('"manifest.json"'), 'build-backend.ps1 must whitelist manifest.json for Nuitka standalone builds');
  assert.ok(
    buildPs1.includes('--include-data-files=$RelFontPath=$RelFontPath'),
    'build-backend.ps1 must pass --include-data-files for whitelisted fonts',
  );
  for (const filename of manifestFonts) {
    assert.ok(buildPs1.includes(`"${filename}"`), `build-backend.ps1 must whitelist ${filename}`);
  }
}

function checkSourceContracts() {
  const mainSrc = fs.readFileSync(path.join(desktop, 'shell/main.cjs'), 'utf8');
  assert.ok(!/shell\s*:\s*true/.test(mainSrc), 'main.cjs must never set shell: true');
  assert.ok(/\bshell\s*:\s*false\b/.test(mainSrc), 'main.cjs must enforce shell: false on execFile');
  assert.ok(!/\bexecSync\b/.test(mainSrc), 'main.cjs must not call execSync');
  assert.ok(mainSrc.includes("'/settings/api-keys'"), 'main.cjs must lock credentials:* to /settings/api-keys');
  assert.ok(
    mainSrc.includes('/^\\/projects\\/\\d+\\/(?:workspace|studios\\/(?:architecture|structural|mepf|civil))$/'),
    'main.cjs must lock cad2d:* IPC to /projects/\\d+/workspace or /projects/\\d+/studios/{architecture,structural,mepf,civil}',
  );
  assert.ok(mainSrc.includes('#18191C'), 'main.cjs must use #18191C dark background');
  assert.ok(mainSrc.includes('#FFFFFF'), 'main.cjs must use #FFFFFF light background');
  assert.ok(mainSrc.includes("nativeTheme.themeSource = 'system'"), 'main.cjs must bind nativeTheme.themeSource to system');
  assert.ok(mainSrc.includes("theme.on('updated'") || mainSrc.includes("nativeTheme.on('updated'"), 'main.cjs must update background on nativeTheme updated');

  const buildWorkspaceSrc = fs.readFileSync(path.join(desktop, 'scripts/build-workspace.cjs'), 'utf8');
  assert.ok(!buildWorkspaceSrc.includes('useDemoProjectId'), 'build-workspace.cjs must not patch removed useDemoProjectId');
  assert.ok(
    buildWorkspaceSrc.includes('NEXT_PUBLIC_STRUVOCIVIL_DESKTOP'),
    'build-workspace.cjs must set NEXT_PUBLIC_STRUVOCIVIL_DESKTOP during build',
  );

  const preloadSrc = fs.readFileSync(path.join(desktop, 'shell/preload.cjs'), 'utf8');
  assert.ok(preloadSrc.includes('struvoDesktop'), 'preload.cjs must expose struvoDesktop');
  assert.ok(preloadSrc.includes('cad2d'), 'preload.cjs must expose struvoDesktop.cad2d');
  assert.ok(preloadSrc.includes('pickLocalTool'), 'preload.cjs must expose pickLocalTool');
  assert.ok(preloadSrc.includes('openExportedFile'), 'preload.cjs must expose openExportedFile');
  assert.ok(preloadSrc.includes('listLocalTools'), 'preload.cjs must expose listLocalTools');
}

function withStubbedElectron(tempDataDir, fn) {
  const ipcHandlers = new Map();
  const sessionEvents = new EventEmitter();
  const exposed = new Map();
  const invoked = [];
  let dialogSelection = { canceled: true, filePaths: [] };

  const fakeSession = {
    setPermissionCheckHandler() {},
    setPermissionRequestHandler() {},
    setDevicePermissionHandler() {},
    on: sessionEvents.on.bind(sessionEvents),
    emit: sessionEvents.emit.bind(sessionEvents),
  };

  const electronStub = {
    app: {
      isPackaged: false,
      commandLine: { appendSwitch() {}, removeSwitch() {} },
      setName() {},
      setAppUserModelId() {},
      getPath(name) {
        if (name === 'userData') return tempDataDir;
        if (name === 'downloads') return path.join(tempDataDir, 'downloads');
        return tempDataDir;
      },
      setPath() {},
      requestSingleInstanceLock: () => false,
      on() {},
      once() {},
      quit() {},
      whenReady: () => new Promise(() => {}),
    },
    BrowserWindow: class {},
    nativeTheme: Object.assign(new EventEmitter(), { shouldUseDarkColors: false, themeSource: 'system' }),
    dialog: {
      showOpenDialog: async () => dialogSelection,
      showErrorBox() {},
    },
    ipcMain: {
      handle(channel, handler) {
        ipcHandlers.set(channel, handler);
      },
    },
    session: {
      fromPartition: () => fakeSession,
    },
    contextBridge: {
      exposeInMainWorld(key, api) {
        exposed.set(key, api);
      },
    },
    ipcRenderer: {
      invoke(channel, payload) {
        invoked.push({ channel, payload });
        return Promise.resolve({ channel, payload });
      },
    },
  };

  const originalLoad = Module._load;
  const mainPath = path.join(desktop, 'shell/main.cjs');
  const preloadPath = path.join(desktop, 'shell/preload.cjs');
  delete require.cache[mainPath];
  delete require.cache[preloadPath];

  Module._load = function patchedLoad(request, parent, isMain) {
    if (request === 'electron') return electronStub;
    return originalLoad.call(this, request, parent, isMain);
  };

  return Promise.resolve()
    .then(async () => {
      const mainMod = require(mainPath);
      require(preloadPath);
      return await fn({
        mainMod,
        ipcHandlers,
        sessionEvents,
        fakeSession,
        exposed,
        invoked,
        setDialogSelection(next) {
          dialogSelection = next;
        },
      });
    })
    .finally(() => {
      Module._load = originalLoad;
      delete require.cache[mainPath];
      delete require.cache[preloadPath];
    });
}

async function runBehavioralTests() {
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'struvo-cad2d-desktop-'));
  fs.mkdirSync(path.join(tempDir, 'downloads'), { recursive: true });
  const fakeExe = path.join(tempDir, 'qcad.exe');
  const fakeDxf = path.join(tempDir, 'downloads', 'sheet-A1.dxf');
  fs.writeFileSync(fakeExe, 'MZ-stub', 'utf8');
  fs.writeFileSync(fakeDxf, '0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n', 'utf8');

  let server;
  try {
    await withStubbedElectron(tempDir, async ctx => {
      const { mainMod, ipcHandlers, sessionEvents, fakeSession, exposed, invoked, setDialogSelection } = ctx;
      const { ORIGIN } = require('../shell/workspace.cjs');

      // 1. Header & exportTypes contracts
      for (const h of ['if-match', 'idempotency-key']) {
        assert.ok(mainMod.requestHeaders.includes(h), `requestHeaders missing ${h}`);
      }
      for (const h of ['x-struvo-cad2d-engine', 'x-struvo-cad2d-license', 'x-struvo-file-sha256']) {
        assert.ok(mainMod.responseHeaders.includes(h), `responseHeaders missing ${h}`);
      }
      for (const ext of ['glb', 'ifc', 'step', 'dxf', 'pdf', 'csv', 'svg', 'png', 'dwg', 'fcstd', 'zip']) {
        assert.ok(mainMod.exportTypes.has(ext), `exportTypes missing ${ext}`);
      }
      assert.equal(mainMod.extractCad2dExportExt('/api/v2/projects/42/cad2d/exports/sheet.dxf'), 'dxf');
      assert.equal(mainMod.extractCad2dExportExt('/api/projects/42/studios/architecture/cad2d/exports/sheet.pdf'), 'pdf');
      for (const studio of ['architecture', 'structural', 'mepf', 'civil']) {
        for (const ext of ['dxf', 'pdf', 'svg', 'zip']) {
          assert.equal(
            mainMod.extractCad2dExportExt(`/api/v2/projects/42/studios/${studio}/cad2d/exports/sheet.${ext}`),
            ext,
            `extractCad2dExportExt failed for ${studio} sheet.${ext}`,
          );
        }
        assert.equal(
          mainMod.extractCad2dExportExt(`/api/v2/projects/42/studios/${studio}/cad2d/exports/publish-batch`),
          'zip',
          `extractCad2dExportExt failed for ${studio} publish-batch`,
        );
      }
      assert.equal(
        mainMod.extractCad2dExportExt('/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch', '?format=pdf&draft_preview=true'),
        'pdf',
      );
      assert.equal(
        mainMod.extractCad2dExportExt('/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch?format=pdf'),
        'pdf',
      );
      assert.equal(
        mainMod.extractCad2dExportExt('/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch', '?format=json'),
        null,
      );
      assert.equal(mainMod.extractCad2dExportExt('/api/v2/projects/42/cad2d/exports/publish-batch'), 'zip');
      assert.equal(mainMod.extractCad2dExportExt('/api/v2/projects/42/studios/unknown/cad2d/exports/sheet.dxf'), null);
      assert.equal(mainMod.extractCad2dExportExt('/api/v2/projects/42/studios/civil/cad2d/exports/sheet.exe'), null);

      // 2. Preload surface & argument sanitization
      const credsApi = exposed.get('struvoCredentials');
      assert.ok(credsApi && Object.isFrozen(credsApi));
      const desktopApi = exposed.get('struvoDesktop');
      assert.ok(desktopApi && Object.isFrozen(desktopApi));
      assert.ok(desktopApi.cad2d && Object.isFrozen(desktopApi.cad2d));
      assert.equal(typeof desktopApi.cad2d.pickLocalTool, 'function');
      assert.equal(typeof desktopApi.cad2d.listLocalTools, 'function');
      assert.equal(typeof desktopApi.cad2d.listVerifiedExports, 'function');
      assert.equal(typeof desktopApi.cad2d.openExportedFile, 'function');

      await desktopApi.cad2d.openExportedFile({
        exportId: '00000000-0000-0000-0000-000000000001',
        toolId: '00000000-0000-0000-0000-000000000002',
        exePath: 'C:\\Windows\\System32\\cmd.exe',
        filePath: 'C:\\evil.bat',
        args: ['/c', 'calc'],
      });
      const lastInvoke = invoked.at(-1);
      assert.equal(lastInvoke.channel, 'cad2d:open-exported-file');
      assert.deepEqual(Object.keys(lastInvoke.payload).sort(), ['exportId', 'toolId']);

      // 3. Attach boundaries with mock window + mock execFile
      const mockWebContents = { id: 1, session: fakeSession, getURL: () => `${ORIGIN}/projects/42/workspace` };
      const otherWebContents = { id: 2 };
      const mockWindow = { webContents: mockWebContents };
      const execCalls = [];
      const mockExecFile = (exe, args, opts) => {
        execCalls.push({ exe, args, opts });
        const proc = new EventEmitter();
        proc.stdin = { end() {} };
        proc.stdout = { destroy() {} };
        proc.stderr = { destroy() {} };
        proc.unref = () => {};
        queueMicrotask(() => proc.emit('spawn'));
        return proc;
      };
      const mockVault = {
        async read() { return 'secret-token'; },
        set: async () => true,
        clear: async () => true,
      };

      mainMod.attachBoundaries(fakeSession, mockVault, {
        targetWindow: () => mockWindow,
        execFile: mockExecFile,
      });

      const workspaceEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/workspace` },
      };
      const studioEvents = [
        'architecture',
        'structural',
        'mepf',
        'civil',
      ].map(studio => ({
        studio,
        event: {
          sender: mockWebContents,
          senderFrame: { parent: null, url: `${ORIGIN}/projects/1/studios/${studio}` },
        },
      }));
      const workspaceWithSlashAndQueryEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/1/workspace/?tab=2d#cad` },
      };
      const studioWithSlashAndQueryEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/studios/structural/?stage=design#cad` },
      };
      const settingsEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/settings/api-keys` },
      };
      const dashboardEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/dashboard` },
      };
      const unknownStudioEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/1/studios/unknown` },
      };
      const nestedStudioRouteEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/studios/architecture/extra` },
      };
      const uppercaseStudioEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/studios/ARCHITECTURE` },
      };
      const subframeWorkspaceEvent = {
        sender: mockWebContents,
        senderFrame: { parent: {}, url: `${ORIGIN}/projects/42/workspace` },
      };
      const subframeStudioEvent = {
        sender: mockWebContents,
        senderFrame: { parent: {}, url: `${ORIGIN}/projects/42/studios/structural` },
      };
      const nonNumericWorkspaceEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/abc/workspace` },
      };
      const nonNumericStudioEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/abc/studios/structural` },
      };
      const evilOriginWorkspaceEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: 'https://evil.example/projects/42/workspace' },
      };
      const evilOriginStudioEvent = {
        sender: mockWebContents,
        senderFrame: { parent: null, url: 'https://evil.example/projects/42/studios/structural' },
      };
      const wrongSenderEvent = {
        sender: otherWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/workspace` },
      };
      const wrongSenderStudioEvent = {
        sender: otherWebContents,
        senderFrame: { parent: null, url: `${ORIGIN}/projects/42/studios/structural` },
      };

      // isWorkspaceFrame directly permits /workspace and all 4 studio routes (ignoring trailing slash/query/hash)
      assert.equal(mainMod.isWorkspaceFrame(workspaceEvent, mockWindow), true);
      assert.equal(mainMod.isWorkspaceFrame(workspaceWithSlashAndQueryEvent, mockWindow), true);
      assert.equal(mainMod.isWorkspaceFrame(studioWithSlashAndQueryEvent, mockWindow), true);
      for (const { studio, event } of studioEvents) {
        assert.equal(mainMod.isWorkspaceFrame(event, mockWindow), true, `isWorkspaceFrame should allow studio ${studio}`);
      }

      // credentials:* locked strictly to /settings/api-keys
      assert.equal(await ipcHandlers.get('credentials:has')(settingsEvent), true);
      assert.equal(await ipcHandlers.get('credentials:has')(workspaceEvent), false);
      assert.equal(await ipcHandlers.get('credentials:has')(studioEvents[0].event), false);
      assert.equal(await ipcHandlers.get('credentials:has')(dashboardEvent), false);
      assert.equal(await ipcHandlers.get('credentials:has')({
        sender: mockWebContents,
        senderFrame: { parent: {}, url: `${ORIGIN}/settings/api-keys` },
      }), false);

      // cad2d:* locked strictly to /projects/\d+/workspace or /projects/\d+/studios/(architecture|structural|mepf|civil) top-level frame
      for (const badEvent of [
        settingsEvent,
        dashboardEvent,
        unknownStudioEvent,
        nestedStudioRouteEvent,
        uppercaseStudioEvent,
        subframeWorkspaceEvent,
        subframeStudioEvent,
        nonNumericWorkspaceEvent,
        nonNumericStudioEvent,
        evilOriginWorkspaceEvent,
        evilOriginStudioEvent,
        wrongSenderEvent,
        wrongSenderStudioEvent,
      ]) {
        assert.equal(mainMod.isWorkspaceFrame(badEvent, mockWindow), false);
        const pickedBad = await ipcHandlers.get('cad2d:pick-local-tool')(badEvent);
        assert.equal(pickedBad.ok, false);
        const listedBad = await ipcHandlers.get('cad2d:list-local-tools')(badEvent);
        assert.equal(listedBad.ok, false);
        const openedBad = await ipcHandlers.get('cad2d:open-exported-file')(badEvent, {
          exportId: '00000000-0000-0000-0000-000000000001',
        });
        assert.equal(openedBad.ok, false);
      }

      // 4. Pick local tool via main-process dialog -> opaque toolId only
      setDialogSelection({ canceled: false, filePaths: [fakeExe] });
      const pickResult = await ipcHandlers.get('cad2d:pick-local-tool')(workspaceEvent);
      assert.equal(pickResult.ok, true);
      assert.ok(/^[0-9a-f-]{36}$/i.test(pickResult.toolId));
      assert.equal(pickResult.fileName, 'qcad.exe');
      assert.equal('exePath' in pickResult, false);

      const listTools = await ipcHandlers.get('cad2d:list-local-tools')(workspaceEvent);
      assert.equal(listTools.ok, true);
      assert.equal(listTools.tools.length, 1);
      assert.equal(listTools.tools[0].toolId, pickResult.toolId);
      assert.equal('exePath' in listTools.tools[0], false);

      // All 4 studio routes + trailing slash/query/hash succeed on cad2d:* IPC
      for (const { studio, event } of studioEvents) {
        const studioTools = await ipcHandlers.get('cad2d:list-local-tools')(event);
        assert.equal(studioTools.ok, true, `cad2d:list-local-tools should succeed for ${studio}`);
        assert.equal(studioTools.tools.length, 1);
      }
      assert.equal((await ipcHandlers.get('cad2d:list-local-tools')(studioWithSlashAndQueryEvent)).ok, true);
      assert.equal((await ipcHandlers.get('cad2d:list-local-tools')(workspaceWithSlashAndQueryEvent)).ok, true);

      // 5. Register verified export via will-download completion
      const downloadItem = new EventEmitter();
      let saveDialogOpts = null;
      downloadItem.getURL = () => `${ORIGIN}/local-api/api/v2/projects/42/cad2d/exports/sheet.dxf`;
      downloadItem.getURLChain = () => [downloadItem.getURL()];
      downloadItem.getFilename = () => 'sheet-A1.dxf';
      downloadItem.setSaveDialogOptions = opts => { saveDialogOpts = opts; };
      downloadItem.getSavePath = () => fakeDxf;

      let prevented = false;
      sessionEvents.emit('will-download', { preventDefault() { prevented = true; } }, downloadItem, mockWebContents);
      assert.equal(prevented, false);
      assert.deepEqual(saveDialogOpts.filters[0].extensions, ['dxf']);
      downloadItem.emit('done', {}, 'completed');

      const exportsListed = await ipcHandlers.get('cad2d:list-verified-exports')(workspaceEvent);
      assert.equal(exportsListed.ok, true);
      assert.equal(exportsListed.exports.length, 1);
      const dxfExportId = exportsListed.exports[0].exportId;
      assert.equal(exportsListed.exports[0].fileName, 'sheet-A1.dxf');
      assert.equal('filePath' in exportsListed.exports[0], false);

      // 6. Reject raw path / extra keys / unknown exportId in cad2d:open-exported-file
      assert.equal((await ipcHandlers.get('cad2d:open-exported-file')(workspaceEvent, { exportId: fakeDxf })).ok, false);
      assert.equal((await ipcHandlers.get('cad2d:open-exported-file')(workspaceEvent, {
        exportId: dxfExportId,
        toolId: pickResult.toolId,
        exePath: 'cmd.exe',
      })).ok, false);
      assert.equal((await ipcHandlers.get('cad2d:open-exported-file')(workspaceEvent, {
        exportId: dxfExportId,
        toolId: pickResult.toolId,
        args: ['--evil'],
      })).ok, false);

      // 7. Verified launch invokes execFile(verifiedExe, [verifiedExportFile], { shell: false })
      const openResult = await ipcHandlers.get('cad2d:open-exported-file')(workspaceEvent, {
        exportId: dxfExportId,
        toolId: pickResult.toolId,
      });
      assert.equal(openResult.ok, true);
      assert.equal(execCalls.length, 1);
      assert.equal(execCalls[0].exe, path.resolve(fakeExe));
      assert.deepEqual(execCalls[0].args, [path.resolve(fakeDxf)]);
      assert.deepEqual(execCalls[0].opts, { shell: false });

      // 8. Verify forward() header forwarding & /local-api CAD2D export staging
      const svgPayload = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"></svg>', 'utf8');
      const svgSha = createHash('sha256').update(svgPayload).digest('hex');
      const zipPayload = Buffer.from('PK\x03\x04stub-zip', 'utf8');
      const zipSha = createHash('sha256').update(zipPayload).digest('hex');
      let seenRequestHeaders = null;
      server = http.createServer((req, res) => {
        seenRequestHeaders = req.headers;
        if (req.url?.includes('publish-batch') && req.url.includes('format=json')) {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ format: 'json', sheet_count: 1 }));
          return;
        }
        if (req.url?.includes('publish-batch')) {
          res.writeHead(200, {
            'Content-Type': 'application/zip',
            'Content-Disposition': 'attachment; filename="structural-sheets.zip"',
            'X-Struvo-Cad2D-Engine': 'ezdxf',
            'X-Struvo-Cad2D-License': 'MIT',
            'X-Struvo-File-SHA256': zipSha,
          });
          res.end(zipPayload);
          return;
        }
        res.writeHead(200, {
          'Content-Type': 'image/svg+xml',
          'Content-Disposition': 'attachment; filename="plan-L1.svg"',
          'X-Struvo-Cad2D-Engine': 'ezdxf',
          'X-Struvo-Cad2D-License': 'MIT',
          'X-Struvo-File-SHA256': svgSha,
        });
        res.end(svgPayload);
      });
      await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
      const { port } = server.address();
      const upstreamOrigin = `http://127.0.0.1:${port}`;
      const incomingHeaders = mainMod.selectHeaders(new Headers({
        Accept: 'image/svg+xml',
        'If-Match': '"cad-etag-1"',
        'Idempotency-Key': 'cmd-123',
        'X-Unauthorized': 'drop-me',
      }), mainMod.requestHeaders);
      const req = new Request(`${ORIGIN}/local-api/api/v2/projects/42/cad2d/exports/sheet.svg?sheet_id=A101`, {
        method: 'GET',
        headers: incomingHeaders,
      });
      const resp = await mainMod.forward(
        req,
        upstreamOrigin,
        '/api/v2/projects/42/cad2d/exports/sheet.svg',
        incomingHeaders,
        undefined,
        { stageCad2dExport: true },
      );
      assert.equal(resp.status, 200);
      assert.equal(seenRequestHeaders['if-match'], '"cad-etag-1"');
      assert.equal(seenRequestHeaders['idempotency-key'], 'cmd-123');
      assert.equal(seenRequestHeaders['x-unauthorized'], undefined);
      assert.equal(resp.headers.get('x-struvo-cad2d-engine'), 'ezdxf');
      assert.equal(resp.headers.get('x-struvo-cad2d-license'), 'MIT');
      assert.equal(resp.headers.get('x-struvo-file-sha256'), svgSha);
      const stagedExportId = resp.headers.get('x-struvo-cad2d-export-id');
      assert.ok(/^[0-9a-f-]{36}$/i.test(stagedExportId));

      const openStaged = await ipcHandlers.get('cad2d:open-exported-file')(workspaceEvent, {
        exportId: stagedExportId,
      });
      assert.equal(openStaged.ok, true);
      assert.equal(execCalls.length, 2);
      assert.equal(execCalls[1].exe, path.resolve(fakeExe));
      assert.ok(execCalls[1].args[0].startsWith(path.resolve(tempDir, 'cad2d-exports')));
      assert.ok(execCalls[1].args[0].endsWith('plan-L1.svg'));
      assert.deepEqual(execCalls[1].opts, { shell: false });

      // 9. Verify studio-scoped sheet & publish-batch export staging
      const batchReq = new Request(
        `${ORIGIN}/local-api/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch?draft_preview=true`,
        { method: 'GET', headers: incomingHeaders },
      );
      const batchResp = await mainMod.forward(
        batchReq,
        upstreamOrigin,
        '/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch',
        incomingHeaders,
        undefined,
        { stageCad2dExport: true },
      );
      assert.equal(batchResp.status, 200);
      const batchExportId = batchResp.headers.get('x-struvo-cad2d-export-id');
      assert.ok(/^[0-9a-f-]{36}$/i.test(batchExportId));
      const openBatch = await ipcHandlers.get('cad2d:open-exported-file')(studioEvents[1].event, {
        exportId: batchExportId,
      });
      assert.equal(openBatch.ok, true);
      assert.equal(execCalls.length, 3);
      assert.ok(execCalls[2].args[0].endsWith('structural-sheets.zip'));

      const batchJsonReq = new Request(
        `${ORIGIN}/local-api/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch?format=json`,
        { method: 'GET', headers: incomingHeaders },
      );
      const batchJsonResp = await mainMod.forward(
        batchJsonReq,
        upstreamOrigin,
        '/api/v2/projects/42/studios/structural/cad2d/exports/publish-batch',
        incomingHeaders,
        undefined,
        { stageCad2dExport: true },
      );
      assert.equal(batchJsonResp.status, 200);
      assert.equal(batchJsonResp.headers.get('x-struvo-cad2d-export-id'), null);

      // 10. Electron dark-mode boot & live nativeTheme background sync
      assert.equal(mainMod.DARK_BACKGROUND_COLOR, '#18191C');
      assert.equal(mainMod.LIGHT_BACKGROUND_COLOR, '#FFFFFF');
      const stubTheme = Object.assign(new EventEmitter(), { shouldUseDarkColors: true });
      assert.equal(mainMod.getWindowBackgroundColor(stubTheme), '#18191C');
      stubTheme.shouldUseDarkColors = false;
      assert.equal(mainMod.getWindowBackgroundColor(stubTheme), '#FFFFFF');
      const bgChanges = [];
      const themeWin = Object.assign(new EventEmitter(), {
        destroyed: false,
        isDestroyed() { return this.destroyed; },
        setBackgroundColor(color) { bgChanges.push(color); },
      });
      mainMod.attachThemeSync(themeWin, stubTheme);
      stubTheme.shouldUseDarkColors = true;
      stubTheme.emit('updated');
      stubTheme.shouldUseDarkColors = false;
      stubTheme.emit('updated');
      themeWin.emit('closed');
      stubTheme.shouldUseDarkColors = true;
      stubTheme.emit('updated');
      assert.deepEqual(bgChanges, ['#18191C', '#FFFFFF']);
    });
  } finally {
    if (server) await new Promise(resolve => server.close(resolve));
    fs.rmSync(tempDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}

async function main() {
  checkSyntax();
  checkPackagers();
  checkSourceContracts();
  await runBehavioralTests();
  console.log('Desktop CAD2D proxy, preload, IPC security boundary, and packager whitelist checks passed.');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
