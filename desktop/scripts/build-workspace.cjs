const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { stageCesium } = require('./stage-cesium.cjs');

const desktop = path.resolve(__dirname, '..');
const repo = path.dirname(desktop);
const source = path.join(repo, 'frontend');
const workspace = path.join(desktop, '.build', 'workspace');
const output = path.join(desktop, '.release', 'workspace');
const env = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
  /^(PATH|SYSTEMROOT|WINDIR|COMSPEC|PATHEXT|TEMP|TMP|APPDATA|LOCALAPPDATA|USERPROFILE|HOMEDRIVE|HOMEPATH|PROGRAMFILES(?:\(X86\))?|PROGRAMDATA|PROCESSOR_.*|NUMBER_OF_PROCESSORS)$/i.test(key)));
Object.assign(env, { NEXT_TELEMETRY_DISABLED: '1', CI: '1' });

function run(command, args) {
  const result = spawnSync(command, args, { cwd: workspace, env, stdio: 'inherit' });
  if (result.error || result.status !== 0) throw result.error || new Error(`Build step exited ${result.status}`);
}

fs.mkdirSync(workspace, { recursive: true });
for (const folder of ['app', 'components', 'hooks', 'lib', 'stores', 'public']) {
  fs.rmSync(path.join(workspace, folder), { recursive: true, force: true });
  fs.cpSync(path.join(source, folder), path.join(workspace, folder), {
    recursive: true,
    filter: file => !/^(?:\.|__tests__$)|\.(?:test|spec)\.[^.]+$/i.test(path.basename(file)),
  });
}
for (const file of ['package.json', 'package-lock.json', 'tsconfig.json', 'next-env.d.ts', 'postcss.config.mjs']) {
  fs.copyFileSync(path.join(source, file), path.join(workspace, file));
}
fs.copyFileSync(path.join(repo, 'backend/app/core/asset-types.json'), path.join(workspace, 'lib/asset-types.generated.json'));
fs.copyFileSync(path.join(desktop, 'frontend/next.config.mjs'), path.join(workspace, 'next.config.mjs'));
fs.copyFileSync(path.join(desktop, 'frontend/credentials.tsx'), path.join(workspace, 'app/settings/api-keys/page.tsx'));
fs.copyFileSync(path.join(desktop, 'frontend/home.tsx'), path.join(workspace, 'app/page.tsx'));
const shellFile = path.join(workspace, 'components/layout/DashboardShell.tsx');
const shell = fs.readFileSync(shellFile, 'utf8').replaceAll('\r\n', '\n');
const demoLink = /          <NavLink\n            href=\{[^\n]*\$\{demoId\}[^\n]*\n[^]*?          \/>\n/;
if (!demoLink.test(shell)) throw new Error('Review the desktop demo navigation exclusion.');
fs.writeFileSync(shellFile, shell.replace(demoLink, '')
  .replace('  Building2,\n', '')
  .replace('import { useDemoProjectId } from "@/lib/useDemoProjectId";\n', '')
  .replace('  const demoId = useDemoProjectId();\n', '')
  .replaceAll('href="/"', 'href="/dashboard"'));
const rootLayout = path.join(workspace, 'app/layout.tsx');
const layout = fs.readFileSync(rootLayout, 'utf8');
if (!layout.includes('export default function RootLayout') || !layout.includes('<ThemeProvider>')) {
  throw new Error('Review nonce propagation to the workspace theme script.');
}
fs.writeFileSync(rootLayout, 'import { headers } from "next/headers";\n' +
  layout.replace('export default function RootLayout', 'export default async function RootLayout')
    .replace('<ThemeProvider>', '<ThemeProvider nonce={(await headers()).get("x-struvo-csp-nonce") ?? undefined}>') +
  '\nexport const dynamic = "force-dynamic";\n');
const themeProvider = path.join(workspace, 'components/ThemeProvider.tsx');
const theme = fs.readFileSync(themeProvider, 'utf8');
if (!theme.includes('{ children }: { children: React.ReactNode }')) throw new Error('Review the desktop theme wrapper.');
fs.writeFileSync(themeProvider, theme
  .replace('{ children }: { children: React.ReactNode }', '{ children, nonce }: { children: React.ReactNode; nonce?: string }')
  .replace('<NextThemesProvider', '<NextThemesProvider nonce={nonce}'));

const npm = path.join(path.dirname(process.execPath), 'node_modules/npm/bin/npm-cli.js');
if (!fs.existsSync(path.join(workspace, 'node_modules/next/package.json')) ||
    !fs.existsSync(path.join(workspace, '.lock-snapshot')) ||
    !fs.readFileSync(path.join(workspace, '.lock-snapshot')).equals(fs.readFileSync(path.join(workspace, 'package-lock.json')))) {
  run(process.execPath, [npm, 'ci', '--no-audit', '--no-fund']);
  fs.copyFileSync(path.join(workspace, 'package-lock.json'), path.join(workspace, '.lock-snapshot'));
}
stageCesium(workspace, path.join(workspace, 'public/cesium'));
fs.rmSync(path.join(workspace, '.next'), { recursive: true, force: true });
run(process.execPath, ['node_modules/next/dist/bin/next', 'build', '--webpack']);

fs.rmSync(output, { recursive: true, force: true });
fs.cpSync(path.join(workspace, '.next/standalone'), output, { recursive: true });
fs.cpSync(path.join(workspace, '.next/static'), path.join(output, '.next/static'), { recursive: true });
fs.cpSync(path.join(workspace, 'public'), path.join(output, 'public'), { recursive: true });
const icon = path.join(desktop, '.release', 'icon.png');
fs.copyFileSync(path.join(source, 'public/brand/app-icon-512.png'), icon);
const tileDirectory = path.join(desktop, '.release', 'appx');
fs.mkdirSync(tileDirectory, { recursive: true });
const sharp = require(path.join(workspace, 'node_modules/sharp'));
Promise.all([
  ['StoreLogo.png', 50],
  ['Square44x44Logo.png', 44],
  ['Square150x150Logo.png', 150],
].map(([name, size]) => sharp(icon).resize(size, size).toFile(path.join(tileDirectory, name)))).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
