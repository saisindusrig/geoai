const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const fs = require('node:fs');
const path = require('node:path');

function startBackend({ desktop, resources, packaged, data, secret, diagnostics = !packaged }) {
  const stage = path.join(desktop, '.build', 'backend');
  const python = path.join(desktop, '.build', 'python', 'Scripts', 'python.exe');
  const command = packaged ? path.join(resources, 'backend', 'struvocivil-backend.exe')
    : fs.existsSync(python) ? python : path.join(desktop, '..', 'backend', '.venv', 'Scripts', 'python.exe');
  const portable = packaged && fs.existsSync(path.join(path.dirname(command), 'python312._pth'));
  const args = portable ? ['-I', '-B', '-c', 'from app.desktop_engine import main; main()']
    : packaged ? [] : ['-E', '-s', '-B', path.join(stage, 'desktop_api.py')];
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
    /^(SYSTEMROOT|WINDIR|TEMP|TMP|SYSTEMDRIVE|USERPROFILE|PROGRAMDATA|LOCALAPPDATA|APPDATA)$/i.test(key)));
  Object.assign(env, {
    STRUVO_LAUNCH_TOKEN: secret,
    STRUVO_DATA_DIR: data,
    PUBLIC_API_URL: 'https://desktop.struvocivil.invalid/local-api',
    REDIS_URL: '',
    OLLAMA_BASE_URL: '',
    // Avoid current-directory and user-controlled executable/DLL search paths.
    PATH: path.join(process.env.SystemRoot || 'C:\\Windows', 'System32'),
  });
  const child = spawn(command, args, {
    cwd: path.dirname(command),
    env,
    windowsHide: true,
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  const lines = createInterface({ input: child.stdout });
  child.stderr.on('data', bytes => {
    if (diagnostics) console.error(bytes.toString());
  });
  child.stdin.on('error', () => {});
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Local backend startup timed out.')), 90_000);
    const fail = error => {
      clearTimeout(timer);
      reject(error instanceof Error ? error : new Error('Local backend exited during startup.'));
    };
    child.once('error', fail);
    child.once('exit', fail);
    lines.on('line', line => {
      const match = /^STRUVO_READY ([0-9]{1,5})$/.exec(line);
      if (!match || Number(match[1]) < 1024 || Number(match[1]) > 65535) return;
      clearTimeout(timer);
      resolve(`http://127.0.0.1:${match[1]}`);
    });
  });
  async function stop() {
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) return;
    const exited = once(child, 'exit').catch(() => {});
    child.stdin.end();
    const timer = setTimeout(() => child.kill(), 9000);
    try { await exited; } finally { clearTimeout(timer); }
  }
  return { child, ready, stop };
}

module.exports = { startBackend };
