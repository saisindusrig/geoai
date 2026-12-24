const { app, BrowserWindow, dialog, ipcMain, nativeTheme, session } = require('electron');
const { execFile } = require('node:child_process');
const { createHash, randomBytes, randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { ORIGIN, MAP_HOSTS, policy, startWorkspace } = require('./workspace.cjs');
const { credentialVault } = require('./vault.cjs');
const { startBackend } = require('./backend.cjs');
const { projectAgent } = require('./project-agent.cjs');

const desktop = path.resolve(__dirname, '..');
const managedOrigin = 'https://struvocivil-api-agskpyxofa-el.a.run.app';
const mapHosts = new Set(MAP_HOSTS);
const exportTypes = new Map([
  ['glb', 'Binary glTF'], ['ifc', 'Industry Foundation Classes'],
  ['step', 'STEP CAD assembly'], ['dxf', 'DXF drawing'],
  ['pdf', 'PDF document'], ['csv', 'CSV spreadsheet'],
  ['svg', 'SVG vector drawing'], ['png', 'PNG raster image'],
  ['dwg', 'AutoCAD DWG drawing'], ['fcstd', 'FreeCAD document'],
  ['zip', 'CAD sheet set archive'],
]);
const cad2dExportExtensions = new Set(['dxf', 'pdf', 'svg', 'png', 'dwg', 'fcstd', 'zip']);
const readMethods = new Set(['GET', 'HEAD']);
const apiMethods = new Set(['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE']);
const requestHeaders = [
  'accept', 'content-type', 'range', 'if-match', 'if-none-match', 'if-modified-since', 'idempotency-key',
];
const nextHeaders = ['rsc', 'next-router-state-tree', 'next-router-prefetch', 'next-router-segment-prefetch', 'next-url'];
const responseHeaders = [
  'content-type', 'content-disposition', 'content-range', 'accept-ranges', 'cache-control', 'etag',
  'last-modified', 'vary', 'content-location', 'content-security-policy', 'x-request-id',
  'x-struvo-cad2d-engine', 'x-struvo-cad2d-license', 'x-struvo-file-sha256',
];
const MAX_VERIFIED_EXPORT_BYTES = 52_428_800;
const MAX_VERIFIED_EXPORT_ENTRIES = 200;
const MAX_VERIFIED_TOOL_ENTRIES = 50;
const OPAQUE_ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const verifiedToolRegistry = new Map();
const verifiedExportRegistry = new Map();
const DARK_BACKGROUND_COLOR = '#18191C';
const LIGHT_BACKGROUND_COLOR = '#FFFFFF';
let lastPickedToolId = null;

function getWindowBackgroundColor(theme = nativeTheme) {
  return theme?.shouldUseDarkColors ? DARK_BACKGROUND_COLOR : LIGHT_BACKGROUND_COLOR;
}

function attachThemeSync(targetWindow, theme = nativeTheme) {
  if (!targetWindow || !theme || typeof theme.on !== 'function') return () => {};
  const updateBackground = () => {
    if (targetWindow && !targetWindow.isDestroyed?.()) {
      targetWindow.setBackgroundColor(getWindowBackgroundColor(theme));
    }
  };
  theme.on('updated', updateBackground);
  const cleanup = () => {
    if (typeof theme.removeListener === 'function') {
      theme.removeListener('updated', updateBackground);
    } else if (typeof theme.off === 'function') {
      theme.off('updated', updateBackground);
    }
  };
  if (typeof targetWindow.once === 'function') {
    targetWindow.once('closed', cleanup);
  }
  return cleanup;
}
let workspace;
let backend;
let window;
let quitting = false;
let stopped = false;

function trusted(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && parsed.origin === ORIGIN && !parsed.username && !parsed.password;
  } catch { return false; }
}

function isTrustedDesktopUrl(url) {
  return trusted(url);
}

function isSettingsApiKeysFrame(event, targetWindow = window) {
  const frame = event?.senderFrame;
  return Boolean(
    event?.sender === targetWindow?.webContents &&
    frame &&
    !frame.parent &&
    isTrustedDesktopUrl(frame.url) &&
    new URL(frame.url).pathname === '/settings/api-keys'
  );
}

const WORKSPACE_PATH_RE = /^\/projects\/\d+\/(?:workspace|studios\/(?:architecture|structural|mepf|civil))$/;

function isWorkspaceFrame(event, targetWindow = window) {
  const frame = event?.senderFrame;
  if (
    event?.sender !== targetWindow?.webContents ||
    !frame ||
    frame.parent ||
    !isTrustedDesktopUrl(frame.url)
  ) {
    return false;
  }
  const pathname = new URL(frame.url).pathname.replace(/\/+$/, '');
  return WORKSPACE_PATH_RE.test(pathname);
}

function sanitizeExportFileName(rawName, fallbackExt = 'dxf') {
  const cleanExt = String(fallbackExt || 'dxf').replace(/[^a-z0-9]/gi, '').toLowerCase() || 'dxf';
  const base = path.win32.basename(String(rawName || `export.${cleanExt}`))
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_');
  return base || `export.${cleanExt}`;
}

function getVerifiedExportsDir() {
  return path.resolve(app.getPath('userData'), 'cad2d-exports');
}

function registerVerifiedTool(selectedPath) {
  const resolved = path.resolve(String(selectedPath || ''));
  const stat = fs.lstatSync(resolved);
  if (!stat.isFile()) throw new Error('Selected tool is not a regular file.');
  if (process.platform === 'win32' && path.extname(resolved).toLowerCase() !== '.exe') {
    throw new Error('Selected Windows CAD tool must be an executable.');
  }
  for (const existing of verifiedToolRegistry.values()) {
    if (existing.exePath === resolved) {
      lastPickedToolId = existing.toolId;
      return { toolId: existing.toolId, fileName: existing.fileName };
    }
  }
  const toolId = randomUUID();
  const entry = { toolId, exePath: resolved, fileName: path.basename(resolved) };
  if (verifiedToolRegistry.size >= MAX_VERIFIED_TOOL_ENTRIES) {
    const oldestKey = verifiedToolRegistry.keys().next().value;
    if (oldestKey) verifiedToolRegistry.delete(oldestKey);
  }
  verifiedToolRegistry.set(toolId, entry);
  lastPickedToolId = toolId;
  return { toolId: entry.toolId, fileName: entry.fileName };
}

function registerVerifiedExport({ filePath, extension, sha256 = null, sourceUrl = null, managedDir = null }) {
  const resolved = path.resolve(String(filePath || ''));
  const stat = fs.lstatSync(resolved);
  if (!stat.isFile()) throw new Error('Exported path is not a regular file.');
  const normalizedExt = String(extension || path.extname(resolved).slice(1)).toLowerCase();
  if (!exportTypes.has(normalizedExt)) throw new Error('Unsupported export extension.');
  let resolvedManagedDir = null;
  if (managedDir) {
    resolvedManagedDir = path.resolve(managedDir);
    const rel = path.relative(resolvedManagedDir, resolved);
    if (!rel || rel.startsWith('..') || path.isAbsolute(rel)) {
      throw new Error('Export file is outside managed export directory.');
    }
  }
  const exportId = randomUUID();
  const entry = {
    exportId,
    filePath: resolved,
    fileName: path.basename(resolved),
    extension: normalizedExt,
    sha256: typeof sha256 === 'string' ? sha256 : null,
    sourceUrl: typeof sourceUrl === 'string' ? sourceUrl : null,
    managedDir: resolvedManagedDir,
    createdAt: Date.now(),
  };
  if (verifiedExportRegistry.size >= MAX_VERIFIED_EXPORT_ENTRIES) {
    const oldestKey = verifiedExportRegistry.keys().next().value;
    if (oldestKey) verifiedExportRegistry.delete(oldestKey);
  }
  verifiedExportRegistry.set(exportId, entry);
  return entry;
}

function launchVerifiedTool(verifiedExe, verifiedExportFile, meta, execImpl = execFile) {
  return new Promise(resolve => {
    let settled = false;
    const child = execImpl(verifiedExe, [verifiedExportFile], { shell: false });
    child.once('error', () => {
      if (settled) return;
      settled = true;
      resolve({ ok: false, error: 'Failed to launch the selected local CAD tool.' });
    });
    child.once('spawn', () => {
      if (settled) return;
      settled = true;
      child.stdin?.end();
      child.stdout?.destroy();
      child.stderr?.destroy();
      child.unref?.();
      resolve({ ok: true, ...meta });
    });
  });
}

function extractCad2dExportExt(route, search = '') {
  const rawRoute = String(route || '');
  const qIndex = rawRoute.indexOf('?');
  const cleanRoute = qIndex >= 0 ? rawRoute.slice(0, qIndex) : rawRoute;
  const rawQuery = search || (qIndex >= 0 ? rawRoute.slice(qIndex) : '');
  const match = /^\/api\/(?:v2\/projects\/\d+\/(?:studios\/(?:architecture|structural|mepf|civil)\/)?cad2d|projects\/\d+\/studios\/(?:architecture|structural|mepf|civil)\/cad2d)\/exports\/(?:sheet\.([a-z0-9]+)|publish-batch)$/i.exec(cleanRoute);
  if (!match) return null;
  if (match[1]) {
    const ext = match[1].toLowerCase();
    return cad2dExportExtensions.has(ext) ? ext : null;
  }
  const format = (new URLSearchParams(rawQuery).get('format') || 'zip').toLowerCase();
  return format === 'zip' || format === 'pdf' ? format : null;
}

async function readBoundedResponseBuffer(body, limitBytes) {
  if (!body) return Buffer.alloc(0);
  const reader = body.getReader();
  const chunks = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return Buffer.concat(chunks);
      total += value.byteLength;
      if (total > limitBytes) {
        await reader.cancel().catch(() => {});
        return null;
      }
      chunks.push(value);
    }
  } catch {
    await reader.cancel().catch(() => {});
    return null;
  }
}

function pageUrl(url) {
  return trusted(url) && !new URL(url).pathname.startsWith('/local-api');
}

function problem(status, detail) {
  return Response.json({ detail }, { status, headers: {
    'Cache-Control': 'no-store', 'Content-Security-Policy': "default-src 'none'",
    'X-Content-Type-Options': 'nosniff',
  } });
}

function selectHeaders(source, names) {
  return new Headers(names.filter(name => source.has(name)).map(name => [name, source.get(name)]));
}

async function forward(request, origin, pathname, headers, body = request.body, options = {}) {
  const destination = new URL(origin);
  destination.pathname = pathname;
  destination.search = new URL(request.url).search;
  const upstream = await fetch(destination, {
    method: request.method, headers, body: body ?? undefined, duplex: 'half',
    redirect: 'manual', signal: request.signal,
  });
  const output = selectHeaders(upstream.headers, responseHeaders);
  for (const [key, value] of upstream.headers) {
    if (key.startsWith('x-struvo-')) output.set(key, value);
  }
  if (upstream.headers.has('location')) {
    const redirect = new URL(upstream.headers.get('location'), ORIGIN);
    if (!pageUrl(redirect.href)) return problem(502, 'Unexpected upstream redirect.');
    output.set('Location', redirect.href);
  }
  if (!output.has('Content-Security-Policy')) output.set('Content-Security-Policy', policy('unused'));
  output.set('X-Content-Type-Options', 'nosniff');
  output.set('Referrer-Policy', 'no-referrer');
  output.set('X-Frame-Options', 'DENY');
  output.set('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=(), usb=()');
  let responseBody = upstream.body;
  const exportExt = options.stageCad2dExport && request.method === 'GET'
    ? extractCad2dExportExt(pathname, destination.search)
    : null;
  if (exportExt && upstream.ok && !upstream.headers.get('content-type')?.toLowerCase().includes('application/json')) {
    const buffer = await readBoundedResponseBuffer(upstream.body, MAX_VERIFIED_EXPORT_BYTES);
    if (buffer) {
      try {
        const expectedSha = upstream.headers.get('x-struvo-file-sha256')?.trim().toLowerCase() || null;
        const actualSha = createHash('sha256').update(buffer).digest('hex').toLowerCase();
        if (!expectedSha || expectedSha === actualSha) {
          const disposition = upstream.headers.get('content-disposition') || '';
          const fileMatch = /filename="?([^";]+)"?/i.exec(disposition);
          const safeName = sanitizeExportFileName(fileMatch?.[1] || `sheet.${exportExt}`, exportExt);
          const exportsDir = getVerifiedExportsDir();
          fs.mkdirSync(exportsDir, { recursive: true });
          const stagedFile = path.join(exportsDir, `${randomUUID()}-${safeName}`);
          fs.writeFileSync(stagedFile, buffer, { flag: 'wx' });
          const registered = registerVerifiedExport({
            filePath: stagedFile,
            extension: exportExt,
            sha256: actualSha,
            sourceUrl: request.url,
            managedDir: exportsDir,
          });
          output.set('X-Struvo-Cad2D-Export-Id', registered.exportId);
        }
      } catch {
        // Non-fatal: still return the export bytes even if desktop staging fails.
      }
      responseBody = buffer;
    } else {
      return problem(502, 'Export exceeded maximum verified size.');
    }
  }
  return new Response(responseBody, { status: upstream.status, headers: output });
}

async function managedAssistant(request, pathname, vault, preParsedInput = null) {
  const bearer = await vault.read();
  if (!bearer) return problem(503, 'Set a managed AI access token in Settings.');
  // Local integer IDs have no relationship to the hosted account's project IDs.
  if (pathname === '/api/assistant/turn' && request.method === 'POST') {
    let input = preParsedInput;
    if (input === null) {
      const reader = request.body?.getReader();
      if (!reader) return problem(400, 'A request body is required.');
      const chunks = [];
      let size = 0;
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > 32_768) {
          await reader.cancel();
          return problem(413, 'The managed assistant accepts text prompts up to 32 KB.');
        }
        chunks.push(value);
      }
      try { input = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { return problem(400, 'Invalid AI request.'); }
    }
    if (!input || typeof input !== 'object' || input.project_id || input.pre_conversation_id || input.revision_id ||
        input.viewport_image || input.attached_image || input.attached_file || input.attachment_ids?.length || input.selected_ids?.length) {
      return problem(422, 'Open the assistant from the dashboard to send a text prompt without local project data.');
    }
    const { request_id, message, model, reasoning_mode } = input;
    return forward(request, managedOrigin, pathname, new Headers({
      Authorization: `Bearer ${bearer}`, 'Content-Type': 'application/json', Accept: 'text/event-stream',
    }), JSON.stringify({ request_id, message, model, reasoning_mode }));
  }
  if (pathname === '/api/assistant/status' && request.method === 'GET') {
    return forward(request, managedOrigin, pathname, new Headers({ Authorization: `Bearer ${bearer}` }));
  }
  return problem(405, 'Unsupported managed AI request.');
}

function attachBoundaries(ses, vault, deps = {}) {
  const getTargetWindow = typeof deps.targetWindow === 'function' ? deps.targetWindow : () => window;
  const dialogImpl = deps.dialog || dialog;
  const execImpl = deps.execFile || execFile;
  ses.setPermissionCheckHandler(() => false);
  ses.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  ses.setDevicePermissionHandler(() => false);
  for (const [name, action] of [
    ['credentials:has', async () => Boolean(await vault.read())],
    ['credentials:set', (_event, value) => vault.set(value)],
    ['credentials:clear', () => vault.clear()],
  ]) {
    ipcMain.handle(name, (event, value) => {
      if (!isSettingsApiKeysFrame(event, getTargetWindow())) return false;
      return action(event, value);
    });
  }
  ipcMain.handle('cad2d:pick-local-tool', async event => {
    const win = getTargetWindow();
    if (!isWorkspaceFrame(event, win)) return { ok: false, error: 'Untrusted workspace frame.' };
    const filters = process.platform === 'win32'
      ? [{ name: 'CAD Applications', extensions: ['exe'] }]
      : [];
    const selection = await dialogImpl.showOpenDialog(win, {
      title: 'Select local CAD application',
      properties: ['openFile'],
      filters,
    });
    if (selection.canceled || !selection.filePaths?.length) {
      return { ok: false, canceled: true };
    }
    try {
      const tool = registerVerifiedTool(selection.filePaths[0]);
      return { ok: true, toolId: tool.toolId, fileName: tool.fileName };
    } catch {
      return { ok: false, error: 'Selected file is not a valid local CAD executable.' };
    }
  });
  ipcMain.handle('cad2d:list-local-tools', event => {
    if (!isWorkspaceFrame(event, getTargetWindow())) {
      return { ok: false, error: 'Untrusted workspace frame.', tools: [] };
    }
    const tools = Array.from(verifiedToolRegistry.values()).map(({ toolId, fileName }) => ({
      toolId,
      fileName,
      isDefault: toolId === lastPickedToolId,
    }));
    return { ok: true, tools };
  });
  ipcMain.handle('cad2d:list-verified-exports', event => {
    if (!isWorkspaceFrame(event, getTargetWindow())) {
      return { ok: false, error: 'Untrusted workspace frame.', exports: [] };
    }
    const exportsList = Array.from(verifiedExportRegistry.values()).map(
      ({ exportId, fileName, extension, sha256, createdAt }) => ({
        exportId,
        fileName,
        extension,
        sha256,
        createdAt,
      }),
    );
    return { ok: true, exports: exportsList };
  });
  ipcMain.handle('cad2d:open-exported-file', async (event, payload) => {
    if (!isWorkspaceFrame(event, getTargetWindow())) {
      return { ok: false, error: 'Untrusted workspace frame.' };
    }
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
      return { ok: false, error: 'Invalid export open request.' };
    }
    if (!Object.keys(payload).every(key => key === 'exportId' || key === 'toolId')) {
      return { ok: false, error: 'Unsupported parameters in export open request.' };
    }
    const { exportId, toolId } = payload;
    if (typeof exportId !== 'string' || !OPAQUE_ID_RE.test(exportId)) {
      return { ok: false, error: 'Valid opaque exportId is required.' };
    }
    const exportRecord = verifiedExportRegistry.get(exportId);
    if (!exportRecord) {
      return { ok: false, error: 'Verified exported file not found.' };
    }
    const resolvedToolId = toolId === undefined || toolId === null ? lastPickedToolId : toolId;
    if (typeof resolvedToolId !== 'string' || !OPAQUE_ID_RE.test(resolvedToolId)) {
      return { ok: false, error: 'Select a local CAD tool first.' };
    }
    const toolRecord = verifiedToolRegistry.get(resolvedToolId);
    if (!toolRecord) {
      return { ok: false, error: 'Verified local CAD tool not found.' };
    }
    let verifiedExe;
    let verifiedExportFile;
    try {
      verifiedExe = path.resolve(toolRecord.exePath);
      verifiedExportFile = path.resolve(exportRecord.filePath);
      if (verifiedExe !== toolRecord.exePath || verifiedExportFile !== exportRecord.filePath) {
        return { ok: false, error: 'Path verification mismatch.' };
      }
      if (exportRecord.managedDir) {
        const rel = path.relative(exportRecord.managedDir, verifiedExportFile);
        if (!rel || rel.startsWith('..') || path.isAbsolute(rel)) {
          return { ok: false, error: 'Export path escaped verified directory.' };
        }
      }
      const exeStat = fs.lstatSync(verifiedExe);
      const fileStat = fs.lstatSync(verifiedExportFile);
      if (!exeStat.isFile() || !fileStat.isFile()) {
        return { ok: false, error: 'Executable or exported file is no longer a regular file.' };
      }
    } catch {
      return { ok: false, error: 'Executable or exported file is unavailable.' };
    }
    return await launchVerifiedTool(verifiedExe, verifiedExportFile, {
      exportId: exportRecord.exportId,
      toolId: toolRecord.toolId,
      fileName: exportRecord.fileName,
    }, execImpl);
  });
  ses.on('will-download', (event, item, sender) => {
    const url = item.getURL();
    const safeDownload = link => trusted(link) || link.startsWith(`blob:${ORIGIN}/`);
    if (sender !== getTargetWindow()?.webContents || !trusted(sender.getURL()) ||
        !item.getURLChain().every(safeDownload) || !safeDownload(url)) {
      event.preventDefault();
      return;
    }
    const extension = path.extname(item.getFilename()).slice(1).toLowerCase();
    if (exportTypes.has(extension)) {
      const name = sanitizeExportFileName(item.getFilename(), extension);
      item.setSaveDialogOptions({
        title: `Save ${exportTypes.get(extension)}`,
        defaultPath: path.join(app.getPath('downloads'), name),
        filters: [{ name: exportTypes.get(extension), extensions: [extension] }],
      });
      if (cad2dExportExtensions.has(extension)) {
        item.once('done', (_doneEvent, state) => {
          if (state !== 'completed') return;
          const savedPath = item.getSavePath?.();
          if (!savedPath) return;
          try {
            registerVerifiedExport({ filePath: savedPath, extension, sourceUrl: url });
          } catch {
            // Ignore if file was moved immediately after completion.
          }
        });
      }
    }
  });
}

async function boot() {
  // Next resolves its request metadata against the working drive. A shortcut
  // or an installer can launch the app from a different Windows drive.
  process.chdir(app.isPackaged ? process.resourcesPath : desktop);
  const data = app.getPath('userData');
  fs.mkdirSync(data, { recursive: true });
  fs.closeSync(fs.openSync(path.join(data, '.desktop-data'), 'a'));
  const nativeTest = !app.isPackaged && process.env.STRUVO_DESKTOP_TEST_DATA && process.env.STRUVO_DESKTOP_TEST_NATIVE === '1';
  const resources = nativeTest ? path.join(desktop, '.release') : process.resourcesPath;
  const launchToken = randomBytes(32).toString('hex');
  const workspaceToken = randomBytes(32).toString('hex');
  backend = startBackend({ desktop, resources, packaged: app.isPackaged || Boolean(nativeTest),
    data, secret: launchToken, diagnostics: !app.isPackaged });
  backend.child.once('exit', () => {
    if (!quitting && window && !window.isDestroyed()) {
      dialog.showErrorBox('StruvoCivil', 'The local project engine stopped. Reopen StruvoCivil to continue.');
      app.quit();
    }
  });
  const backendUrl = await backend.ready;
  workspace = await startWorkspace(path.join(desktop, '.release/workspace'), workspaceToken);
  const ses = session.fromPartition('persist:struvocivil-workspace');
  const vault = credentialVault(data);
  const agent = projectAgent({ backendUrl, launchToken, vault, managedOrigin, origin: ORIGIN });
  app.once('before-quit', agent.shutdown);
  attachBoundaries(ses, vault);

  ses.protocol.handle('https', async request => {
    const url = new URL(request.url);
    const source = request.headers.get('origin');
    try {
      if (url.origin !== ORIGIN) {
        if (!mapHosts.has(url.hostname) || url.port || url.username || url.password || !readMethods.has(request.method)) {
          return problem(403, 'Network destination is outside the desktop workspace.');
        }
        // Never follow a map provider redirect to an unapproved host.
        return await ses.fetch(request.url, {
          method: request.method, headers: selectHeaders(request.headers, ['accept', 'range', 'origin']),
          credentials: 'omit', redirect: 'error', signal: request.signal, bypassCustomProtocolHandlers: true,
        });
      }
      if ((source && source !== ORIGIN) || request.headers.get('sec-fetch-site') === 'cross-site') {
        return problem(403, 'Untrusted workspace origin.');
      }
      if (url.pathname.startsWith('/local-api/')) {
        const route = url.pathname.slice('/local-api'.length);
        if (!apiMethods.has(request.method) || !/^\/(?:api|files)\//.test(route)) return problem(404, 'Route not found.');
        const decodedRoute = decodeURIComponent(route);
        if (decodedRoute.startsWith('/api/assistant/project-plan') || decodedRoute.startsWith('/api/desktop/project-agent')) {
          return await agent.handle(request, route);
        }
        if (route === '/api/assistant/status') {
          if (await vault.read()) {
            return await managedAssistant(request, route, vault);
          }
        }
        if (route === '/api/assistant/turn' && request.method === 'POST') {
          const rawBuf = await readBoundedResponseBuffer(request.body, 4_194_304);
          if (rawBuf === null) return problem(413, 'Assistant request exceeded maximum size.');
          let parsedTurn = null;
          try { parsedTurn = JSON.parse(rawBuf.toString('utf8')); } catch { return problem(400, 'Invalid AI request.'); }
          const isProjectOrPreProjectTurn = Boolean(
            parsedTurn && typeof parsedTurn === 'object' && (
              parsedTurn.project_id ||
              parsedTurn.pre_conversation_id ||
              parsedTurn.revision_id ||
              parsedTurn.viewport_image ||
              parsedTurn.attached_image ||
              parsedTurn.attached_file ||
              (Array.isArray(parsedTurn.attachment_ids) && parsedTurn.attachment_ids.length > 0) ||
              (Array.isArray(parsedTurn.selected_ids) && parsedTurn.selected_ids.length > 0)
            )
          );
          if (!isProjectOrPreProjectTurn && await vault.read()) {
            return await managedAssistant(request, route, vault, parsedTurn);
          }
          const headers = selectHeaders(request.headers, requestHeaders);
          headers.set('Origin', ORIGIN);
          headers.set('X-Struvo-Launch-Token', launchToken);
          return await forward(request, backendUrl, route, headers, rawBuf, { stageCad2dExport: true });
        }
        const headers = selectHeaders(request.headers, requestHeaders);
        headers.set('Origin', ORIGIN);
        headers.set('X-Struvo-Launch-Token', launchToken);
        return await forward(request, backendUrl, route, headers, request.body, { stageCad2dExport: true });
      }
      if (!readMethods.has(request.method) || url.pathname.startsWith('/local-api') || url.pathname === '/_next/image') {
        return problem(405, 'Unsupported workspace request.');
      }
      const headers = selectHeaders(request.headers, [...requestHeaders, ...nextHeaders]);
      headers.set('X-Struvo-Workspace', workspaceToken);
      return await forward(request, workspace.url, url.pathname, headers);
    } catch {
      return problem(502, 'The requested desktop service is unavailable.');
    }
  });
  ses.webRequest.onBeforeRequest((details, callback) => {
    const url = new URL(details.url);
    const permitted = url.protocol === 'https:' && (url.origin === ORIGIN || mapHosts.has(url.hostname));
    callback({ cancel: !permitted && !['blob:', 'data:', 'devtools:'].includes(url.protocol) });
  });

  nativeTheme.themeSource = 'system';
  window = new BrowserWindow({
    title: 'StruvoCivil', width: 1440, height: 950, minWidth: 960, minHeight: 640,
    backgroundColor: getWindowBackgroundColor(nativeTheme), show: false, autoHideMenuBar: true,
    icon: path.join(desktop, '.release/icon.png'),
    webPreferences: {
      session: ses, preload: path.join(__dirname, 'preload.cjs'),
      sandbox: true, contextIsolation: true, nodeIntegration: false, webSecurity: true,
      webviewTag: false, navigateOnDragDrop: false, devTools: !app.isPackaged,
    },
  });
  attachThemeSync(window, nativeTheme);
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  for (const eventName of ['will-navigate', 'will-redirect']) {
    window.webContents.on(eventName, (event, url) => { if (!pageUrl(event.url ?? url)) event.preventDefault(); });
  }
  window.webContents.on('will-frame-navigate', (event, details) => {
    const url = typeof details === 'string' ? details : event.url ?? details?.url;
    if (pageUrl(url) || (!event.isMainFrame && url?.startsWith(`blob:${ORIGIN}/`))) return;
    event.preventDefault();
  });
  window.webContents.on('will-attach-webview', event => event.preventDefault());
  window.once('ready-to-show', () => window?.show());
  await window.loadURL(`${ORIGIN}/dashboard`);
}

app.setName('StruvoCivil');
app.setAppUserModelId('com.struvocivil.desktop');
if (!app.isPackaged && process.env.STRUVO_DESKTOP_TEST_DATA) {
  app.setPath('userData', process.env.STRUVO_DESKTOP_TEST_DATA);
}
if (app.isPackaged) {
  for (const option of [
    'no-sandbox', 'disable-setuid-sandbox', 'disable-web-security', 'ignore-certificate-errors',
    'remote-debugging-port', 'remote-debugging-pipe', 'host-resolver-rules', 'proxy-server',
  ]) app.commandLine.removeSwitch(option);
}
delete process.env.NODE_TLS_REJECT_UNAUTHORIZED;
app.commandLine.appendSwitch('force_high_performance_gpu');
app.commandLine.appendSwitch('disable-background-timer-throttling');
app.commandLine.appendSwitch('no-proxy-server');

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (window?.isMinimized()) window.restore();
    window?.focus();
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', event => {
    if (stopped) return;
    event.preventDefault();
    if (quitting) return;
    quitting = true;
    workspace?.server.close();
    workspace?.server.closeAllConnections();
    void Promise.resolve(backend?.stop()).finally(() => {
      stopped = true;
      app.quit();
    });
  });
  app.whenReady().then(boot).catch(error => {
    if (!app.isPackaged) console.error(error);
    dialog.showErrorBox('StruvoCivil', 'The desktop workspace could not start.');
    app.quit();
  });
}

module.exports = {
  DARK_BACKGROUND_COLOR,
  LIGHT_BACKGROUND_COLOR,
  attachBoundaries,
  attachThemeSync,
  exportTypes,
  extractCad2dExportExt,
  forward,
  getWindowBackgroundColor,
  isSettingsApiKeysFrame,
  isTrustedDesktopUrl,
  isWorkspaceFrame,
  launchVerifiedTool,
  registerVerifiedExport,
  registerVerifiedTool,
  requestHeaders,
  responseHeaders,
  selectHeaders,
  trusted,
  verifiedExportRegistry,
  verifiedToolRegistry,
};
