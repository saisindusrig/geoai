const fs = require('node:fs');
const path = require('node:path');

function stageCesium(workspace, target) {
  const ionSource = fs.readFileSync(path.join(workspace, 'node_modules/@cesium/engine/Source/Core/Ion.js'), 'utf8');
  const exampleToken = /(?:defaultToken|defaultAccessToken)\s*=\s*["'](eyJ[A-Za-z0-9._-]+)["']/.exec(ionSource)?.[1];
  if (!exampleToken) throw new Error('Review the Cesium package for changes to its bundled example token.');
  fs.cpSync(path.join(workspace, 'node_modules/cesium/Build/Cesium'), target, { recursive: true });
  for (const name of ['Cesium.js', 'index.js', 'index.cjs']) {
    const asset = path.join(target, name);
    const content = fs.readFileSync(asset, 'utf8');
    // Knockout discovers the global object as the browser bundle is loaded.
    // Use the standard global directly so that strict CSP can forbid eval.
    const discoverGlobal = /this\|\|\(0,eval\)\(["']this["']\)/g;
    if (!content.includes(exampleToken) || !discoverGlobal.test(content)) {
      throw new Error(`Review the staged Cesium amendments for ${name}`);
    }
    fs.writeFileSync(asset, content.replaceAll(exampleToken, '').replace(discoverGlobal, 'globalThis'));
  }
}

module.exports = { stageCesium };
