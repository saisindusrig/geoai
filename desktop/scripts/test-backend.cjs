const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { startBackend } = require('../shell/backend.cjs');
const { ORIGIN } = require('../shell/workspace.cjs');

const desktop = path.resolve(__dirname, '..');
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'struvo-desktop-'));
fs.closeSync(fs.openSync(path.join(data, '.desktop-data'), 'w'));
const packaged = process.argv.includes('--compiled');
const resources = path.join(desktop, '.release');
const secret = randomBytes(32).toString('hex');
const headers = { Origin: ORIGIN, 'X-Struvo-Launch-Token': secret, 'Content-Type': 'application/json' };
let backend;

async function run() {
  backend = startBackend({ desktop, resources, packaged, data, secret, diagnostics: true });
  const url = await backend.ready;
  assert.equal((await fetch(`${url}/api/health`)).status, 403);
  assert.equal((await fetch(`${url}/api/health`, { headers: { Origin: ORIGIN } })).status, 403);
  assert.equal((await fetch(`${url}/api/health`, { headers: { ...headers, Origin: 'https://example.org' } })).status, 403);
  assert.equal((await fetch(`${url}/api/health`, { headers: { ...headers, 'X-Struvo-Launch-Token': 'wrong' } })).status, 403);
  assert.equal((await fetch(`${url}/api/health`, { headers })).status, 200);
  const privateAgentRoute = `${url}/api/desktop/project-agent/internal/1/00000000-0000-0000-0000-000000000000/request`;
  assert.equal((await fetch(privateAgentRoute, { headers })).status, 403);
  assert.equal((await fetch(`${url}/docs`, { headers })).status, 404);
  assert.equal((await fetch(`${url}/api/projects/demo`, { headers })).status, 404);
  assert.deepEqual(await (await fetch(`${url}/api/projects`, { headers })).json(), []);
  const response = await fetch(`${url}/api/projects`, {
    method: 'POST', headers, body: JSON.stringify({ name: 'Desktop smoke project' }),
  });
  assert.equal(response.status, 201, await response.clone().text());
  const { id } = await response.json();
  const saved = await fetch(`${url}/api/projects/${id}`, {
    method: 'PUT', headers, body: JSON.stringify({ name: 'Desktop smoke project saved' }),
  });
  assert.equal(saved.status, 200, await saved.clone().text());
  for (const [format, prefix] of [['csv', 'item_name,quantity'], ['pdf', '%PDF-']]) {
    const exported = await fetch(`${url}/api/projects/${id}/exports/${format}`, { headers });
    assert.equal(exported.status, 200, await exported.clone().text());
    assert.ok((await exported.text()).startsWith(prefix));
  }
  const postCatalog = async (route, body) => {
    const response = await fetch(url + '/api/catalog/' + route, { method: 'POST', headers, body: JSON.stringify(body) });
    assert.equal(response.status, 200, response.ok ? '' : await response.text());
    return response.json();
  };
  const { component } = await postCatalog('hardware/component', {
    component_id: 'desktop-plate', catalog_id: 'hw.plate.structural', variant_id: '400x400x20-3x2',
  });
  const [solid] = await postCatalog('native-geometry', { components: [component] });
  assert.ok(solid.mesh.triangles.length > 100 && solid.mesh_volume_error <= 0.005);
  assert.equal(Object.keys(solid.anchors).length, 12);
  for (const format of ['step', 'ifc']) {
    const part = await fetch(url + '/api/catalog/part/' + format, {
      method: 'POST', headers, body: JSON.stringify({ universal: component.universal, size: component.geometry.size }),
    });
    const body = await part.text();
    assert.equal(part.status, 200, body.slice(0, 500));
    assert.ok(body.includes(format === 'step' ? 'AP242' : 'IFC4'));
  }
  const createFlyover = async () => {
    const result = await fetch(`${url}/api/projects`, {
      method: 'POST', headers,
      body: JSON.stringify({ name: 'Demo Flyover (Bengaluru)', project_type: 'flyover' }),
    });
    assert.equal(result.status, 201, await result.clone().text());
    return (await result.json()).id;
  };
  const legacyDemo = await createFlyover();
  const userFlyover = await createFlyover();
  await backend.stop();
  assert.equal(backend.child.exitCode, 0);
  await assert.rejects(fetch(`${url}/api/health`, { headers }));
  assert.ok(fs.existsSync(path.join(data, 'geoai_local.db')));
  let revisionId;
  const db = new DatabaseSync(path.join(data, 'geoai_local.db'));
  try {
    const scenarioId = db.prepare("INSERT INTO design_scenarios (project_id, name, status) VALUES (?, 'CAD', 'completed')").run(id).lastInsertRowid;
    const document = { project_id: id, scenario_id: scenarioId, components: [component] };
    revisionId = db.prepare(`INSERT INTO model_revisions (project_id, design_scenario_id, revision_number, document_json, source)
      VALUES (?, ?, 1, ?, 'manual_edit')`).run(id, scenarioId, JSON.stringify(document)).lastInsertRowid;
    db.prepare(`INSERT INTO design_scenarios (project_id, name, status, design_output_json)
                VALUES (?, 'Demo Scenario', 'completed', ?)`).run(legacyDemo, '{"ai_provider":"mock-seed"}');
  } finally {
    db.close();
  }
  backend = startBackend({ desktop, resources, packaged, data, secret, diagnostics: true });
  const reopened = await backend.ready;
  const project = await (await fetch(`${reopened}/api/projects/${id}`, { headers })).json();
  assert.equal(project.name, 'Desktop smoke project saved');
  for (const route of ['/api/projects', '/api/projects/summaries']) {
    const results = await (await fetch(`${reopened}${route}`, { headers })).json();
    assert.deepEqual(results.map(row => row.id ?? row.project_id).sort((a, b) => a - b), [id, userFlyover]);
  }
  for (const [format, signature] of [['step', 'MANIFOLD_SOLID_BREP'], ['ifc', 'IFCTRIANGULATEDFACESET']]) {
    const exported = await fetch(`${reopened}/api/projects/${id}/exports/model.${format}?revision_id=${revisionId}`, { headers });
    const content = await exported.text();
    assert.equal(exported.status, 200, content.slice(0, 500));
    assert.equal(exported.headers.get('X-Struvo-Revision-Id'), String(revisionId));
    assert.ok(content.includes(signature));
  }
  console.log('Loopback admission, native CAD, STEP and IFC4, SQLite persistence, and clean shutdown passed.');
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
}).finally(async () => {
  await backend?.stop();
  fs.rmSync(data, { recursive: true, force: true });
});
