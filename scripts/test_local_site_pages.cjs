const fs=require('node:fs'),path=require('node:path');
const repo=path.resolve(__dirname,'..'),root=path.join(repo,'.local-development/synthetic_20261027b0000001'),out=path.join(root,'stabilization');
const {chromium}=require(path.join(repo,'frontend/node_modules/playwright-core')),base='http://127.0.0.1:3047';
const routes=['/','/login','/dashboard','/projects/new','/projects/1/workspace','/projects/1/scenarios','/projects/1/estimate','/projects/1/cost','/projects/1/timeline','/projects/1/report','/projects/1/analysis','/projects/1/map','/projects/1/model','/settings','/settings/api-keys','/diagnostics','/privacy','/admin/usage','/admin/templates','/admin/rates','/admin/audit'];
const result={at:new Date().toISOString(),scope:'Passive original route inventory with synthetic PostgreSQL owner; no analysis, solver, provider, upload, or project mutation commands',routes:[],blocked:[]};let browser;
const deadline=setTimeout(()=>void browser?.close(),480000);
(async()=>{try{
 const manifest=JSON.parse(fs.readFileSync(path.join(root,'owned-processes.json'),'utf8'));
 const health=await fetch(base+'/local-api/api/health',{signal:AbortSignal.timeout(10000)});if(!health.ok||health.headers.get('x-struvocivil-local-instance')!==manifest[0].instance||manifest.some(e=>!e.log.startsWith(root+path.sep)))throw Error('Verified disposable instance required');
 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:false,chromiumSandbox:true,ignoreDefaultArgs:['--enable-unsafe-swiftshader','--unsafely-disable-devtools-self-xss-warnings','--disable-client-side-phishing-detection','--disable-ipc-flooding-protection','--disable-popup-blocking'],env:{SystemRoot:process.env.SystemRoot,WINDIR:process.env.WINDIR,TEMP:path.join(root,'temp'),TMP:path.join(root,'temp')}});
 const context=await browser.newContext({viewport:{width:1600,height:900},serviceWorkers:'block',acceptDownloads:false});
 await context.route('**/*',route=>{const u=new URL(route.request().url());if([base,'http://127.0.0.1:8047'].includes(u.origin))return route.continue();result.blocked.push(u.origin+u.pathname);return route.abort('blockedbyclient')});
 const page=await context.newPage();page.on('dialog',d=>d.dismiss());let observed=null;
 page.on('pageerror',e=>observed?.errors.push(e.message));page.on('response',r=>{if(r.status()>=400)observed?.httpErrors.push({path:new URL(r.url()).pathname,status:r.status()})});
 await page.goto(base+'/login?next=/dashboard',{waitUntil:'domcontentloaded',timeout:60000});await page.locator('input[type=email]').fill('synthetic-pg-owner@example.invalid');await page.locator('input[type=password]').fill('Synthetic-postgres-only-20261027!');await page.getByRole('button',{name:/sign in|log in/i}).filter({hasNotText:'Google'}).first().click();await page.waitForURL(u=>!u.pathname.startsWith('/login'),{timeout:30000});
 for(const route of routes){
  const entry={route,errors:[],httpErrors:[]};observed=entry;
  try{const response=await page.goto(base+route,{waitUntil:'domcontentloaded',timeout:60000});await page.waitForTimeout(1800);entry.status=response.status();entry.finalPath=new URL(page.url()).pathname;entry.headings=await page.locator('h1,h2').allTextContents();entry.text=(await page.locator('body').innerText()).slice(0,6500);entry.buttons=await page.getByRole('button').allTextContents();await page.screenshot({path:path.join(out,'route-'+route.replace(/\W+/g,'-')+'.png')});entry.visited=true;}catch(error){entry.failure=error.message}
  result.routes.push(entry);fs.writeFileSync(path.join(out,'page-inventory.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({route,status:entry.status,errors:entry.errors,headings:entry.headings,failure:entry.failure}));
 }
 result.complete=true;
}catch(error){result.failure=error.message;process.exitCode=1}finally{clearTimeout(deadline);if(browser)await browser.close();fs.writeFileSync(path.join(out,'page-inventory.json'),JSON.stringify(result,null,2));}})();
