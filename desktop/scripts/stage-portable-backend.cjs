const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const desktop = path.resolve(__dirname, '..');
const builds = path.join(desktop, '.build');
const staged = path.join(builds, 'backend/app');
const portable = path.join(builds, 'portable-backend');
const native = path.join(builds, 'native-app');
const python = path.resolve(process.argv[2] || path.join(builds, 'python/Scripts/python.exe'));

if (!process.argv.includes('--assemble-only')) {
  const [base, vendor] = JSON.parse(execFileSync(python, ['-I', '-c',
    'import json,sys,sysconfig; print(json.dumps([sys.base_prefix, sysconfig.get_path("purelib")]))',
  ], { encoding: 'utf8' }));
  fs.rmSync(portable, { recursive: true, force: true });
  fs.mkdirSync(portable, { recursive: true });
  fs.copyFileSync(path.join(base, 'python.exe'), path.join(portable, 'struvocivil-backend.exe'));
  fs.copyFileSync(path.join(base, 'LICENSE.txt'), path.join(portable, 'LICENSE-Python.txt'));
  for (const name of fs.readdirSync(base).filter(name => /^(python(?:3|312)|vcruntime140(?:_1)?)\.dll$/i.test(name))) {
    fs.copyFileSync(path.join(base, name), path.join(portable, name));
  }
  const excluded = /^(?:__pycache__|tests?|test_data|idlelib|turtledemo|tkinter|ensurepip|site-packages|nuitka|_pytest|pytest|ordered_set|zstandard)(?:$|[.-])/i;
  for (const [source, destination] of [[path.join(base, 'Lib'), 'Lib'], [path.join(base, 'DLLs'), 'DLLs'], [vendor, 'vendor']]) {
    fs.cpSync(source, path.join(portable, destination), {
      recursive: true,
      filter: file => file === source || (!excluded.test(path.basename(file)) &&
        !/^\.env(?:$|\.)|\.(?:pyc|pyo|pth|pfx)$/i.test(path.basename(file))),
    });
  }
  fs.writeFileSync(path.join(portable, 'python312._pth'), '.\nDLLs\nLib\nvendor\n', 'ascii');
}
if (process.argv.includes('--runtime-only')) process.exit(0);
const catalogs = fs.readdirSync(path.join(staged, 'core'))
  .filter(name => /^(?:[a-z_]+_catalog|coverage_registry)\.json$/.test(name))
  .map(name => 'core/' + name);
const optionalAssets = ['services/exports/assets/fonts/Osifont.ttf']
  .filter(asset => fs.existsSync(path.join(staged, asset)));
for (const asset of [...catalogs, 'core/asset-types.json', 'services/exports/assets/struvocivil-main-light.png', 'experimental/cad_review.html', ...optionalAssets]) {
  const target = path.join(portable, 'app', asset);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(path.join(staged, asset), target);
}

const moduleFile = fs.readdirSync(native).find(name => /^app(?:\..+)?\.pyd$/i.test(name));
if (!moduleFile) throw new Error('Compiled StruvoCivil package is missing.');
fs.copyFileSync(path.join(native, moduleFile), path.join(portable, moduleFile));
