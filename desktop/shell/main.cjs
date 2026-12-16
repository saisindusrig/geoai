const { app, BrowserWindow, dialog, ipcMain, session } = require('electron');
const { randomBytes } = require('node:crypto');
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
]);
const readMethods = new Set(['GET', 'HEAD']);
const apiMethods = new Set(['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE']);
const requestHeaders = ['accept', 'content-type', 'range', 'if-none-match', 'if-modified-since'];
const nextHeaders = ['rsc', 'next-router-state-tree', 'next-router-prefetch', 'next-router-segment-prefetch', 'next-url'];
const responseHeaders = [
  'content-type', 'content-disposition', 'content-range', 'accept-ranges', 'cache-control', 'etag',
  'last-modified', 'vary', 'content-location', 'content-security-policy', 'x-request-id',
];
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

async function forward(request, origin, pathname, headers, body = request.body) {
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
  return new Response(upstream.body, { status: upstream.status, headers: output });
}

async function managedAssistant(request, pathname, vault) {
  const bearer = await vault.read();
  if (!bearer) return problem(503, 'Set a managed AI access token in Settings.');
  // Local integer IDs have no relationship to the hosted account's project IDs.
  if (pathname === '/api/assistant/turn' && request.method === 'POST') {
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
    let input;
    try { input = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { return problem(400, 'Invalid AI request.'); }
    if (!input || typeof input !== 'object' || input.project_id || input.revision_id ||
        input.viewport_image || input.attached_image || input.attached_file || input.selected_ids?.length) {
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

function attachBoundaries(ses, vault) {
  ses.setPermissionCheckHandler(() => false);
  ses.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  ses.setDevicePermissionHandler(() => false);
  for (const [name, action] of [
    ['credentials:has', async () => Boolean(await vault.read())],
    ['credentials:set', (_event, value) => vault.set(value)],
    ['credentials:clear', () => vault.clear()],
  ]) {
    ipcMain.handle(name, (event, value) => {
      const frame = event.senderFrame;
      if (event.sender !== window?.webContents || !frame || frame.parent ||
          !trusted(frame.url) || new URL(frame.url).pathname !== '/settings/api-keys') return false;
      return action(event, value);
    });
  }
  ses.on('will-download', (event, item, sender) => {
    const url = item.getURL();
    const safeDownload = link => trusted(link) || link.startsWith(`blob:${ORIGIN}/`);
    if (sender !== window?.webContents || !trusted(sender.getURL()) ||
        !item.getURLChain().every(safeDownload) || !safeDownload(url)) {
      event.preventDefault();
      return;
    }
    const extension = path.extname(item.getFilename()).slice(1).toLowerCase();
    if (exportTypes.has(extension)) {
      const name = path.win32.basename(item.getFilename()).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_');
      item.setSaveDialogOptions({
        title: `Save ${exportTypes.get(extension)}`,
        defaultPath: path.join(app.getPath('downloads'), name),
        filters: [{ name: exportTypes.get(extension), extensions: [extension] }],
      });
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
        if (route === '/api/assistant/turn' || route === '/api/assistant/status') {
          if (!await vault.read() && route === '/api/assistant/status') {
            // Preserve the local unavailable state and model selector metadata.
          } else {
            return await managedAssistant(request, route, vault);
          }
        }
        const headers = selectHeaders(request.headers, requestHeaders);
        headers.set('Origin', ORIGIN);
        headers.set('X-Struvo-Launch-Token', launchToken);
        return await forward(request, backendUrl, route, headers);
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

  window = new BrowserWindow({
    title: 'StruvoCivil', width: 1440, height: 950, minWidth: 960, minHeight: 640,
    backgroundColor: '#111827', show: false, autoHideMenuBar: true,
    icon: path.join(desktop, '.release/icon.png'),
    webPreferences: {
      session: ses, preload: path.join(__dirname, 'preload.cjs'),
      sandbox: true, contextIsolation: true, nodeIntegration: false, webSecurity: true,
      webviewTag: false, navigateOnDragDrop: false, devTools: !app.isPackaged,
    },
  });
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
