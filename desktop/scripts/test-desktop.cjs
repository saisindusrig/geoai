const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');

const desktop = path.resolve(__dirname, '..');
const repoRoot = path.resolve(desktop, '..');
const { _electron: electron } = require(path.join(desktop, '.build/workspace/node_modules/playwright'));
const { ORIGIN } = require('../shell/workspace.cjs');

async function verifyStagedExportFonts() {
  const manifestPath = path.join(repoRoot, 'backend/app/services/exports/assets/fonts/manifest.json');
  const manifest = JSON.parse(fsSync.readFileSync(manifestPath, 'utf8'));
  const expectedFiles = ['manifest.json', ...(manifest.fonts || []).map(f => f.filename)];
  for (const candidateRoot of [
    path.join(desktop, '.build/backend/app/services/exports/assets/fonts'),
    path.join(desktop, '.release/backend/app/services/exports/assets/fonts'),
  ]) {
    if (!fsSync.existsSync(candidateRoot)) continue;
    for (const file of expectedFiles) {
      assert.ok(fsSync.existsSync(path.join(candidateRoot, file)), `Staged desktop backend missing font ${file} in ${candidateRoot}`);
    }
  }
}

async function verifyDesktopThemeBoot(instance, page) {
  const initialThemeSource = await instance.evaluate(({ nativeTheme }) => nativeTheme.themeSource);
  assert.equal(initialThemeSource, 'system');

  await instance.evaluate(({ nativeTheme }) => { nativeTheme.themeSource = 'dark'; });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.waitForFunction(() => document.documentElement.classList.contains('dark'));
  const darkWindowBg = await instance.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBackgroundColor().toUpperCase(),
  );
  assert.equal(darkWindowBg, '#18191C');
  const darkBodyBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  assert.equal(darkBodyBg, 'rgb(24, 25, 28)');

  await instance.evaluate(({ nativeTheme }) => { nativeTheme.themeSource = 'light'; });
  await page.emulateMedia({ colorScheme: 'light' });
  await page.waitForFunction(() => !document.documentElement.classList.contains('dark'));
  const lightWindowBg = await instance.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].getBackgroundColor().toUpperCase(),
  );
  assert.equal(lightWindowBg, '#FFFFFF');
  await instance.evaluate(({ nativeTheme }) => { nativeTheme.themeSource = 'system'; });
}

async function switchToCesium(page) {
  await page.getByTestId('studio-shell').waitFor({ timeout: 60_000 });
  const btn = page.getByTestId('viewport-mode-cesium');
  if (await btn.isVisible()) {
    await btn.click();
  } else {
    const select = page.getByRole('combobox', { name: 'Viewport Mode' });
    await select.waitFor({ state: 'visible', timeout: 60_000 });
    await select.selectOption('cesium');
  }
}

async function openAssistant(page) {
  const assistant = page.getByRole('complementary', { name: 'StruvoCivil Assistant' });
  const studioToggle = page.getByTestId('studio-ai-toggle');
  const legacyToggle = page.getByRole('button', { name: 'StruvoCivil Assistant', exact: true });
  await assistant.or(studioToggle).or(legacyToggle).first().waitFor({ timeout: 30_000 });
  if (await assistant.isVisible().catch(() => false)) return assistant;
  if (await studioToggle.isVisible().catch(() => false)) {
    await studioToggle.click();
  } else {
    await legacyToggle.click();
  }
  await assistant.waitFor({ timeout: 30_000 });
  return assistant;
}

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
    await page.addLocatorHandler(
      page.getByRole('button', { name: 'Dismiss standards update banner' }),
      async btn => { await btn.click(); },
    );
    await page.waitForURL(`${ORIGIN}/dashboard`);
    return page;
  }
  try {
    await verifyStagedExportFonts();
    let page = await open();
    await verifyDesktopThemeBoot(instance, page);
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
    const workspaceUrl = page.url();
    const projectId = Number(new URL(workspaceUrl).pathname.split('/')[2]);
    await switchToCesium(page);
    await page.locator('.cesium-widget canvas').waitFor({ timeout: 60_000 });
    const canvas = await page.evaluate(() => {
      const gl = document.createElement('canvas').getContext('webgl2', { powerPreference: 'high-performance' });
      if (!gl) return null;
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    });
    assert.ok(canvas, 'WebGL 2 should be available');
    console.log(`WebGL renderer: ${canvas}`);
    // Exercise the actual component viewer and downloads with external browser traffic blocked.
    const offline = route => new URL(route.request().url()).origin === ORIGIN ? route.continue() : route.abort();
    await page.route('**/*', offline);
    await page.getByTestId('studio-switch-structural').click();
    await page.locator('[data-testid="studio-shell"][data-active-studio="structural"]').waitFor({ timeout: 60_000 });
    await page.getByTestId('workflow-step-design').click();
    await page.getByRole('button', { name: /Add Structural Parts & Components/i }).click();
    await page.getByRole('button', { name: 'Hardware & Plates', exact: true }).click();
    const inspector = page.getByLabel('Live 3D Precision Component Inspector');
    await inspector.getByText(/Native CAD/).waitFor({ timeout: 60000 });
    await inspector.locator('canvas').waitFor();
    if (process.env.STRUVO_CATALOG_SCREENSHOT) {
      await inspector.screenshot({ path: process.env.STRUVO_CATALOG_SCREENSHOT });
    }
    for (const extension of ['glb', 'ifc', 'step', 'dxf', 'pdf', 'csv']) {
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
      const part = extension === 'ifc' || extension === 'step';
      if (part) {
        console.log('Testing offline component download', extension);
        await inspector.getByRole('button', { name: extension === 'step' ? 'STEP' : 'IFC4', exact: true }).click();
      } else await page.evaluate(extension => {
        const href = URL.createObjectURL(new Blob(['desktop export smoke test']));
        const link = document.createElement('a');
        link.href = href;
        link.download = `sample.${extension}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
      }, extension);
      const { options, state } = await Promise.race([
        result, new Promise((_, reject) => setTimeout(() => reject(new Error('No download for ' + extension)), 45000).unref()),
      ]);
      assert.deepEqual(options.filters[0].extensions, [extension]);
      assert.equal(state, 'completed');
      const text = await fs.readFile(destination, 'utf8');
      if (part) assert.ok(text.includes(extension === 'step' ? 'AP242' : 'IFC4'));
      else assert.equal(text, 'desktop export smoke test');
    }
    await page.unroute('**/*', offline);
    await page.getByRole('button', { name: /Add Structural Parts & Components/i }).click();
    console.log('Native offline component preview and STEP / IFC4 downloads passed.');
    const managedOrigin = 'https://struvocivil-api-agskpyxofa-el.a.run.app';
    const credential = 'offline-smoke-credential-test';
    await instance.evaluate((_electron, { managedOrigin, credential }) => {
      const nativeFetch = globalThis.fetch;
      globalThis.projectAgentRequests = [];
      globalThis.fetch = (url, options) => {
        if (new URL(url).origin !== managedOrigin) return nativeFetch(url, options);
        const accepted = new Headers(options.headers).get('Authorization') === `Bearer ${credential}`;
        if (new URL(url).pathname === '/api/assistant/project-plan' && accepted) {
          const request = JSON.parse(options.body);
          globalThis.projectAgentRequests.push(request);
          if (request.prompt === 'Simulate offline') return Promise.reject(new TypeError('Mock offline'));
          if (request.prompt === 'Wait for cancellation') return new Promise((_, reject) => {
            options.signal.addEventListener('abort', () => reject(options.signal.reason), { once: true });
          });
          if (request.prompt.startsWith('Preview a column')) return Promise.resolve(Response.json({ steps: [{
            tool: 'prepare_primitive_preview',
            arguments: { primitive: 'column', name: 'Preview column', units: 'm', dimensions: [0.4, 0.5, 3],
              position: [5, 0, 1.5], position_reference: 'local_enu_center', rotation_deg: [0, 0, 0],
              parent_id: null, provenance: 'user_dimensions_conceptual' },
          }] }));
          return Promise.resolve(Response.json({ steps: [
            { tool: 'list_components' }, { tool: 'check_layout' }, { tool: 'read_quantities' },
          ] }));
        }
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
    const database = new DatabaseSync(path.join(data, 'geoai_local.db'));
    try {
      database.exec('PRAGMA busy_timeout=5000');
      const scenario = Number(database.prepare("INSERT INTO design_scenarios (project_id,name,status) VALUES (?,'Agent fixture','completed')").run(projectId).lastInsertRowid);
      const document = {
        schema_version: 1, project_id: projectId, scenario_id: scenario, project_type: 'unclassified',
        units: 'metric', origin: { lng: 77, lat: 12, elevation_m: 0, heading_deg: 0 },
        generator_parameters: {}, metadata: { frame: 'local_enu_meters' },
        components: [{ id: 'local-only-component', name: 'Local-only column', category: 'column', parent_id: null,
          visible: true, locked: false, geometry: { kind: 'box', size: [0.4, 0.4, 3] },
          transform: { position: [0, 0, 1.5], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: 'Appearance', color: '#60A5FA' } }],
      };
      const revision = Number(database.prepare(`INSERT INTO model_revisions
        (project_id,design_scenario_id,revision_number,document_json,source) VALUES (?,?,1,?,'manual_edit')`)
        .run(projectId, scenario, JSON.stringify(document)).lastInsertRowid);
      database.prepare('INSERT INTO quantity_estimates (design_scenario_id,model_revision_id,concrete_m3) VALUES (?,?,42.25)')
        .run(scenario, revision);
    } finally { database.close(); }
    await page.goto(workspaceUrl);
    await switchToCesium(page);
    await page.locator('.cesium-widget canvas').waitFor({ timeout: 60_000 });
    const assistant = await openAssistant(page);
    const prompt = assistant.getByRole('textbox', { name: 'Project task' });
    const runTask = assistant.getByRole('button', { name: 'Run task' });
    await prompt.fill('Inspect saved components and summarize quantities');
    assert.equal(await runTask.isDisabled(), true);
    assert.equal(await page.evaluate(async project => {
      const response = await fetch(`/local-api/api/desktop/project-agent/${project}/runs`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision_id: 1, prompt: 'Attempt without cloud consent' }),
      });
      return response.status;
    }, projectId), 403);
    assert.deepEqual(await instance.evaluate(() => globalThis.projectAgentRequests), []);
    await assistant.getByRole('button', { name: 'Allow cloud planning' }).click();
    await assistant.getByText('Cloud planning allowed for this project', { exact: true }).waitFor();
    await prompt.fill('Inspect saved components and summarize quantities');
    await runTask.click();
    await assistant.getByText('42.25 m³', { exact: true }).waitFor();
    const outbound = await instance.evaluate(() => globalThis.projectAgentRequests);
    assert.equal(outbound.length, 1);
    assert.deepEqual(Object.keys(outbound[0]).sort(), ['component_counts', 'follow_up', 'prompt', 'request_id']);
    assert.deepEqual(outbound[0].component_counts, { column: 1 });
    await prompt.fill('Simulate offline');
    await runTask.click();
    await assistant.getByText('The managed planner could not be reached. Try again when online.', { exact: true }).waitFor();
    await prompt.fill('Wait for cancellation');
    await runTask.click();
    await assistant.getByRole('button', { name: 'Stop task' }).waitFor();
    await assistant.getByRole('button', { name: 'Revoke cloud permission' }).click();
    await assistant.getByText('Cloud permission revoked.', { exact: true }).waitFor();
    await prompt.fill('Still denied');
    assert.equal(await runTask.isDisabled(), true);
    assert.equal(await page.evaluate(async project => {
      const response = await fetch(`/local-api/api/desktop/project-agent/%69nternal/${project}/00000000-0000-0000-0000-000000000000/request`);
      return response.status;
    }, projectId), 404);
    await assistant.getByRole('button', { name: 'Allow cloud planning' }).click();
    let proposalIndex = 0;
    const openProposal = async () => {
      await prompt.fill('Preview a column 0.4 by 0.5 by 3 m centered at ENU [5, 0, 1.5] m, yaw 0 degrees.');
      const created = page.waitForResponse(response => response.url().endsWith('/runs') && response.request().method() === 'POST');
      await runTask.click();
      const task = await (await created).json();
      const turn = assistant.locator('article').filter({ hasText: 'Preview a column' }).nth(proposalIndex++);
      await turn.getByRole('button', { name: 'Review 3D preview' }).click();
      const review = page.getByRole('region', { name: 'Supervised column review' });
      const applyBtn = review.getByRole('button', { name: 'Apply column' });
      await applyBtn.waitFor();
      await page.waitForFunction(
        () => {
          const btn = Array.from(document.querySelectorAll('section[aria-label="Supervised column review"] button')).find(b => b.textContent?.includes('Apply column'));
          return Boolean(btn && !btn.hasAttribute('disabled'));
        },
        undefined,
        { timeout: 30_000 },
      );
      return { task, review };
    };
    const savedRevision = () => page.evaluate(async project => {
      const response = await fetch(`/local-api/api/projects/${project}/scenarios/1/model-revisions/latest`);
      return response.json();
    }, projectId);
    const first = await openProposal();
    await first.review.getByRole('button', { name: 'Cancel proposal' }).click();
    assert.equal((await savedRevision()).revision_number, 1);
    if (!(await assistant.isVisible())) await openAssistant(page);
    const second = await openProposal();
    assert.notEqual(second.task.id, first.task.id);
    await second.review.getByRole('button', { name: 'Apply column' }).click();
    await second.review.getByText('Column applied to the editor draft · not saved.').waitFor();
    assert.equal((await savedRevision()).revision_number, 1);
    await second.review.getByRole('button', { name: 'Save model revision' }).click();
    await second.review.getByText(/Saved column in revision/).waitFor();
    const savedModel = await savedRevision();
    assert.equal(savedModel.revision_number, 2);
    assert.ok(savedModel.document.components.some(component => component.name === 'Preview column'));
    await page.goto(`${ORIGIN}/settings/api-keys`);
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
    await page.goto(workspaceUrl);
    const reopenedAssistant = await openAssistant(page);
    await reopenedAssistant.getByText('42.25 m³', { exact: true }).waitFor();
    console.log('Electron launch, local agent evidence, consent, offline handling, preview approval, and UI persistence passed.');
  } finally {
    await instance?.close();
    await fs.rm(data, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
