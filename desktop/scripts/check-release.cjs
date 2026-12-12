const fs = require('node:fs');
const path = require('node:path');

module.exports = async function checkRelease() {
  const release = path.resolve(__dirname, '../.release');
  for (const file of ['icon.png', 'workspace/.next/BUILD_ID', 'backend/struvocivil-backend.exe']) {
    if (!fs.existsSync(path.join(release, file))) throw new Error(`Missing release input ${file}`);
  }
  const backend = path.join(release, 'backend');
  const portable = fs.existsSync(path.join(backend, 'python312._pth'));
  if (portable && !fs.readdirSync(backend).some(name => /^app(?:\..+)?\.pyd$/i.test(name))) {
    throw new Error('The compiled StruvoCivil package is missing.');
  }
  for (const area of ['backend', 'workspace']) {
    const files = fs.readdirSync(path.join(release, area), { recursive: true, withFileTypes: true });
    const unsafe = files.find(entry => {
      const parent = entry.parentPath.replaceAll('\\', '/');
      const relative = path.relative(backend, entry.parentPath).split(path.sep);
      if (portable && area === 'backend' && ['vendor', 'Lib'].includes(relative[0]) &&
          /\.py$/i.test(entry.name) && relative[1] !== 'app' &&
          !(relative.length === 1 && entry.name === 'app.py')) return false;
      // PROJ's coordinate-reference catalogue and certifi's public trust
      // certificates are dependency data required by the offline engine.
      if (area === 'backend' && entry.name === 'proj.db' && /\/(pyproj|rasterio|fiona|pyogrio)\//i.test(parent)) return false;
      const certificateBundle = (entry.name === 'cacert.pem' && /\/(certifi|botocore)$/.test(parent)) ||
        (entry.name === 'roots.pem' && parent.endsWith('/grpc/_cython/_credentials'));
      if (area === 'backend' && certificateBundle) {
        const contents = fs.readFileSync(path.join(entry.parentPath, entry.name), 'utf8');
        return !contents.includes('-----BEGIN CERTIFICATE-----') || /PRIVATE KEY/.test(contents);
      }
      return /^\.env(?:$|\.)|\.(?:py|pyc|pyo|db|sqlite|sqlite3|pem|pfx)$/i.test(entry.name);
    });
    if (unsafe) throw new Error(`Unexpected release input ${area}/${unsafe.name}`);
  }
};
