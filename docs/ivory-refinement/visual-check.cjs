// Isolated UI fixtures only: no backend requests or account data.
const { chromium } = require('../../frontend/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
const base = 'http://127.0.0.1:3149';
const output = __dirname;
const homeOnly = process.argv.includes('--home-only');
const results = { fixtureOnly: true, pages: [], errors: [] };
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  try {
    const context = await browser.newContext({ reducedMotion: 'reduce', serviceWorkers: 'block' });
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.pathname.includes('/api/')) {
        let json = [];
        if (url.pathname.endsWith('/auth/config')) json = { mode: 'local_development', password_login_allowed: true, registration_allowed: false, firebase_project_id: null, firebase: { enabled: false, ready: false, code: 'visual_fixture', message: 'Isolated visual fixture' } };
        else if (url.pathname.endsWith('/api/projects')) json = [{ id: 90001, name: 'Visual review fixture', description: 'Synthetic project for UI review', construction_type: 'building', status: 'draft', created_at: '2026-10-27T00:00:00Z', updated_at: '2026-10-27T00:00:00Z', center_lat: null, center_lng: null }];
        else if (url.pathname.endsWith('/api/project-folders')) json = [];
        else if (url.pathname.endsWith('/api/projects/90001')) json = { id:90001, name:'Visual review fixture', construction_type:'building', status:'draft' };
        else if (url.pathname.endsWith('/90001/scenarios')) json = [{ id:90002, name:'Synthetic draft — no engineering validation', status:'draft', created_at:'2026-10-27T00:00:00Z', assumptions_json:['Visual fixture only. Not an engineering design.'], design_output_json:{summary:'Synthetic document used to review typography and warning presentation. No calculated or validated engineering results are supplied.', risks:['Engineering validation unavailable in this visual fixture.']} }];
        else if (url.pathname.endsWith('/90001/exports/files')) json = [];
        else if (/\/(estimates|site-analysis)$/.test(url.pathname)) return route.fulfill({status:404,json:{detail:'No fixture results'}});
        else if (url.pathname.includes('runtime-config')) json = { cesium_ion_token: null, google_maps_api_key: null };
        else return route.fulfill({ status: 503, json: { detail: 'Unavailable in isolated visual review' } });
        return route.fulfill({ json });
      }
      return url.origin === base ? route.continue() : route.abort();
    });
    const page = await context.newPage();
    page.on('pageerror', error => results.errors.push(error.message));
    for (const [width, height] of [[1600,900],[1440,900],[1280,800],[768,1024],[390,844]]) {
      await page.setViewportSize({ width, height });
      for (const [name, route] of [['home','/'],['login','/login'],['dashboard','/dashboard'],['workspace','/projects/999999/workspace?local=1'],['report','/projects/90001/report'],['settings','/settings']]) {
        if (homeOnly && name !== 'home') continue;
        await page.goto(base + route, { waitUntil: 'domcontentloaded', timeout: 120000 });
        await page.waitForFunction(() => !document.body.innerText.includes('Checking authentication configuration'), { timeout: 30000 });
        await page.waitForTimeout(name === 'workspace' ? 7000 : 1200);
        if(name === 'home') {
          await page.locator('.geo-home').evaluate(el=>{el.scrollTop=0;});
          await page.waitForTimeout(500);
        }
        await page.screenshot({ path: path.join(output, `after-${name}-${width}.png`), animations: 'disabled' });
        results.pages.push(await page.evaluate(({ name, width, height }) => ({ name, width, height, background: getComputedStyle(document.body).backgroundColor, color: getComputedStyle(document.body).color, horizontalOverflow: document.documentElement.scrollWidth > innerWidth, heading: document.querySelector('h1,h2')?.textContent, canvasCount: document.querySelectorAll('canvas').length }), {name,width,height}));
        if(name === 'login' && width === 1440) {
          const field = page.getByLabel('Email', {exact:true});
          await field.focus();
          results.focus = await field.evaluate(el => ({outline: getComputedStyle(el).outlineStyle, shadow:getComputedStyle(el).boxShadow}));
        }
        if(name === 'dashboard') {
          const radius=await page.locator('.hub-concept-card').first().evaluate(el=>getComputedStyle(el).borderRadius);
          if(radius!=='12px') throw Error(`Card radius ${radius}`);
        }
        if(name === 'home') {
          const color=await page.locator('.geo-hero h1').evaluate(el=>getComputedStyle(el).color);
          if(color!=='rgb(24, 45, 53)') throw Error(`Hero contrast: ${color}`);
        }
        if(name === 'home' && width === 1440) {
          await page.locator('.geo-footer').scrollIntoViewIfNeeded();
          await page.screenshot({path:path.join(output,'after-home-footer-1440.png')});
        }
      }
      fs.writeFileSync(path.join(output, homeOnly ? 'home-results.json' : 'visual-results.json'), JSON.stringify(results,null,2));
    }
  } finally { await browser.close(); }
  console.log(JSON.stringify(results,null,2));
})().catch(error => { console.error(error); process.exitCode=1; });
