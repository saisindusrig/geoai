const { createServer } = require('node:http');
const { once } = require('node:events');
const { randomBytes, timingSafeEqual } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const ORIGIN = 'https://desktop.struvocivil.invalid';
const MAP_HOSTS = [
  'tiles.openfreemap.org', 'tile.openstreetmap.org', 'server.arcgisonline.com',
  'elevation3d.arcgis.com', 'basemaps.cartocdn.com', 'a.basemaps.cartocdn.com',
  'b.basemaps.cartocdn.com', 'c.basemaps.cartocdn.com', 'd.basemaps.cartocdn.com',
  'tiles.maps.eox.at', 'services.terrascope.be', 'gibs.earthdata.nasa.gov', 'bhuvan-vec2.nrsc.gov.in',
];
const maps = MAP_HOSTS.map(host => `https://${host}`).join(' ');

function policy(nonce) {
  return [
    "default-src 'none'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic' 'wasm-unsafe-eval'`,
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self'",
    `img-src 'self' data: blob: ${maps}`,
    `connect-src 'self' blob: data: ${maps}`,
    "worker-src 'self' blob:",
    "media-src 'self' blob:",
    "frame-src 'self' blob:",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
  ].join('; ');
}

async function startWorkspace(directory, secret) {
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, '.next/required-server-files.json'), 'utf8'));
  process.env.NODE_ENV = 'production';
  process.env.NEXT_TELEMETRY_DISABLED = '1';
  process.env.__NEXT_PRIVATE_STANDALONE_CONFIG = JSON.stringify(manifest.config);
  const { getRequestHandlers } = require(path.join(directory, 'node_modules/next/dist/server/lib/start-server'));
  const token = Buffer.from(secret, 'ascii');
  let handler;
  const server = createServer((req, res) => {
    const candidate = Buffer.from(req.headers['x-struvo-workspace'] || '', 'ascii');
    if (!handler || candidate.length !== token.length || !timingSafeEqual(candidate, token) ||
        req.socket.remoteAddress !== '127.0.0.1' || req.headers.host !== `127.0.0.1:${server.address().port}` ||
        !req.url?.startsWith('/') || req.url.startsWith('//')) {
      res.writeHead(403).end();
      return;
    }
    delete req.headers['x-struvo-workspace'];
    const nonce = randomBytes(24).toString('base64');
    const csp = policy(nonce);
    req.headers['content-security-policy'] = csp;
    req.headers['x-struvo-csp-nonce'] = nonce;
    res.setHeader('Content-Security-Policy', csp);
    res.setHeader('Cache-Control', 'no-store');
    void handler(req, res).catch(() => {
      if (!res.headersSent) res.writeHead(500);
      res.end();
    });
  });
  server.listen(0, '127.0.0.1');
  try {
    await once(server, 'listening');
    const { port } = server.address();
    const result = await getRequestHandlers({ dir: directory, port, hostname: '127.0.0.1', isDev: false, quiet: true, server });
    handler = result.requestHandler;
    return { server, url: `http://127.0.0.1:${port}` };
  } catch (error) {
    server.close();
    throw error;
  }
}

module.exports = { ORIGIN, MAP_HOSTS, policy, startWorkspace };
