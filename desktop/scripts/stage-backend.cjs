const fs = require('node:fs');
const path = require('node:path');

const desktop = path.resolve(__dirname, '..');
const source = path.resolve(desktop, '../backend/app');
const target = path.join(desktop, '.build', 'backend');
const app = path.join(target, 'app');
const assets = new Set(['asset-types.json', 'cad_review.html', 'struvocivil-main-light.png', 'Osifont.ttf']);
fs.rmSync(app, { recursive: true, force: true });
fs.cpSync(source, app, {
  recursive: true,
  filter: file => {
    const name = path.basename(file);
    return name !== '__pycache__' && !name.startsWith('.') &&
      (fs.statSync(file).isDirectory() || name.endsWith('.py') || assets.has(name) || /^(?:[a-z_]+_catalog|coverage_registry)\.json$/.test(name));
  },
});
fs.copyFileSync(path.join(desktop, 'backend/desktop_api.py'), path.join(target, 'desktop_api.py'));
fs.copyFileSync(path.join(target, 'desktop_api.py'), path.join(app, 'desktop_engine.py'));
fs.copyFileSync(path.join(desktop, 'backend/project_visibility.py'), path.join(app, 'db/project_visibility.py'));
const settingsFile = path.join(app, 'core/config.py');
const settings = fs.readFileSync(settingsFile, 'utf8');
const original = '    settings = Settings()';
if (settings.split(original).length !== 2) throw new Error('Review the desktop Settings source restriction.');
fs.writeFileSync(settingsFile, settings.replace(original, '    settings = Settings(_env_file=None, _secrets_dir=None)'));

const initFile = path.join(app, 'db/init_db.py');
const init = fs.readFileSync(initFile, 'utf8').replaceAll('\r\n', '\n');
const demoSeed = /        # Demo project references user_id=1;[^]*?(?=        db.commit\(\))/;
if (!demoSeed.test(init) || !init.match(demoSeed)[0].includes('ensure_demo_project(db)')) {
  throw new Error('Review the desktop demo startup exclusion.');
}
fs.writeFileSync(initFile, init.replace(demoSeed, ''));

const projectsFile = path.join(app, 'api/routes/projects.py');
const projects = fs.readFileSync(projectsFile, 'utf8').replaceAll('\r\n', '\n');
const listFilter = '.filter(Project.user_id == user_id)\n        .order_by(Project.updated_at.desc())';
const demoRoute = /    """Return the read-only seeded demo[^]*?(?=\n\n@router.get\("\/\{project_id\}")/;
if (projects.split(listFilter).length !== 3 || !demoRoute.test(projects)) {
  throw new Error('Review the desktop project visibility overlay.');
}
fs.writeFileSync(projectsFile, projects
  .replace('from app.db.session import', 'from app.db.project_visibility import visible_desktop_project\nfrom app.db.session import')
  .replaceAll(listFilter, listFilter.replace('== user_id)', '== user_id, visible_desktop_project())'))
  .replace(demoRoute, '    raise HTTPException(404, "Demo project is unavailable in the desktop app")\n'));
