const path = require('node:path');

module.exports = async function checkArchive({ appOutDir }) {
  const { listPackage } = await import('@electron/asar');
  const archive = path.join(appOutDir, 'resources', 'app.asar');
  const files = new Set(listPackage(archive).map(file => file.replaceAll('\\', '/')));
  for (const file of [
    '/shell/main.cjs',
    '/.release/icon.png',
    '/.release/workspace/.next/BUILD_ID',
    '/.release/workspace/public/cesium/Cesium.js',
    '/.release/workspace/node_modules/next/dist/server/lib/start-server.js',
  ]) {
    if (!files.has(file)) throw new Error(`Packaged workspace is missing ${file}`);
  }
};
