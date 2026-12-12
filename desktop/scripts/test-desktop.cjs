const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');

const desktop = path.resolve(__dirname, '..');
const { _electron: electron } = require(path.join(desktop, '.build/workspace/node_modules/playwright'));
const { ORIGIN } = require('../shell/workspace.cjs');

async function run() {
  const data = await fs.mkdtemp(path.join(os.tmpdir(), 'struvo-ui-'));
  const name = 'Desktop smoke project';
  let instance;
  async function open() {
    instance = await electron.launch({
      executablePath: require('electron'),
      args: [desktop], timeout: 120_000,
      env: { ...process.env, STRUVO_DESKTOP_TEST_DATA: data, STRUVO_DESKTOP_TEST_NATIVE: process.argv.includes('--compiled') ? '1' : '0' },
    });
    instance.process().stderr.on('data', chunk => process.stderr.write(chunk));
    const page = await instance.firstWindow({ timeout: 120_000 });
    page.on('pageerror', error => console.error(error.message));
    page.on('console', msg => { if (msg.type() === 'error') console.error(msg.text()); });
    await page.waitForURL(`${ORIGIN}/dashboard`);
    return page;
  }
  try {
    let page = await open();
    await page.goto(ORIGIN);
    await page.waitForURL(`${ORIGIN}/dashboard`);
    assert.equal(await page.getByText('Demo Flyover (Bengaluru)', { exact: true }).count(), 0);
    await page.getByRole('button', { name: /^new project$/i }).first().click();
    const dialog = page.getByRole('dialog', { name: 'New project' });
    await dialog.getByRole('textbox', { name: 'Project name' }).fill(name);
    const created = page.waitForResponse(response => response.url().endsWith('/api/projects') && response.request().method() === 'POST');
    await dialog.getByRole('button', { name: /^create project$/i }).click();
    assert.equal((await created).status(), 201);
    await page.waitForURL(/\/projects\/\d+\/workspace/);
    await page.locator('.cesium-widget canvas').waitFor({ timeout: 60_000 });
    const canvas = await page.evaluate(() => {
      const gl = document.createElement('canvas').getContext('webgl2', { powerPreference: 'high-performance' });
      if (!gl) return null;
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    });
    assert.ok(canvas, 'WebGL 2 should be available');
    console.log(`WebGL renderer: ${canvas}`);
    for (const extension of ['glb', 'ifc', 'pdf', 'csv']) {
      const destination = path.join(data, `sample.${extension}`);
      const result = instance.evaluate(async ({ BrowserWindow }, { destination }) => {
        const contents = BrowserWindow.getAllWindows()[0].webContents;
        return new Promise(resolve => contents.session.once('will-download', (_event, item) => {
          const options = item.getSaveDialogOptions();
          item.once('done', (_event, state) => resolve({ options, state }));
          // Substitute a disposable destination for the interactive Windows dialog.
          item.setSavePath(destination);
        }));
      }, { destination });
      await page.evaluate(extension => {
        const href = URL.createObjectURL(new Blob(['desktop export smoke test']));
        const link = document.createElement('a');
        link.href = href;
        link.download = `sample.${extension}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
      }, extension);
      const { options, state } = await result;
      assert.deepEqual(options.filters[0].extensions, [extension]);
      assert.equal(state, 'completed');
      assert.equal(await fs.readFile(destination, 'utf8'), 'desktop export smoke test');
    }
    const managedOrigin = 'https://struvocivil-api-agskpyxofa-el.a.run.app';
    const credential = 'offline-smoke-credential-test';
    await instance.evaluate((_electron, { managedOrigin, credential }) => {
      const nativeFetch = globalThis.fetch;
      globalThis.fetch = (url, options) => {
        if (new URL(url).origin !== managedOrigin) return nativeFetch(url, options);
        const accepted = options.headers.get('Authorization') === `Bearer ${credential}`;
        return Promise.resolve(Response.json({ accepted }, { status: accepted ? 200 : 401 }));
      };
    }, { managedOrigin, credential });
    await page.goto(`${ORIGIN}/settings/api-keys`);
    await page.getByLabel('Access token').fill(credential);
    await page.getByRole('button', { name: 'Save token', exact: true }).click();
    await page.getByText('Managed AI credential saved.', { exact: true }).waitFor();
    const ciphertext = await fs.readFile(path.join(data, 'managed-ai.dpapi'));
    assert.ok(ciphertext.length && !ciphertext.includes(credential));
    assert.deepEqual(await page.evaluate(async () => {
      const response = await fetch('/local-api/api/assistant/status');
      return response.json();
    }), { accepted: true });
    await page.getByRole('button', { name: 'Remove saved token', exact: true }).click();
    await page.getByText('Managed AI credential removed.', { exact: true }).waitFor();
    await assert.rejects(fs.access(path.join(data, 'managed-ai.dpapi')));
    await page.goto(`${ORIGIN}/dashboard`);
    await page.getByRole('button', { name: `Project options for ${name}` }).click();
    await page.getByRole('button', { name: 'Rename project', exact: true }).click();
    await page.getByRole('textbox', { name: 'Project name' }).fill(`${name} saved`);
    const updated = page.waitForResponse(response => /\/api\/projects\/\d+$/.test(response.url()) && response.request().method() === 'PUT');
    await page.getByRole('button', { name: 'Save name', exact: true }).click();
    assert.equal((await updated).status(), 200);
    await instance.close();
    instance = undefined;
    await fs.access(path.join(data, 'geoai_local.db'));
    page = await open();
    await page.getByRole('button', { name: `Project options for ${name} saved` }).waitFor();
    console.log('Electron launch, Cesium, native export routing, encrypted credentials, and UI persistence passed.');
  } finally {
    await instance?.close();
    await fs.rm(data, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
