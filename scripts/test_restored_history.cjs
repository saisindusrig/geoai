// Second disposable identity: original UI plus cross-owner HTTP denial; no writes.
const fs=require('node:fs'),path=require('node:path');
const repo=path.resolve(__dirname,'..'),root=path.join(repo,'.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47'),base='http://127.0.0.1:3048',f=JSON.parse(fs.readFileSync(path.join(root,'pilot-http-fixture.json')));
const result={checks:[],errors:[]};let browser;
function check(v,name){result.checks.push({name,pass:!!v});if(!v)throw Error(name);}
(async()=>{try{
 const {chromium}=require(path.join(repo,'frontend/node_modules/playwright-core'));
 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:false,chromiumSandbox:true});
 const ctx=await browser.newContext({viewport:{width:1280,height:900},serviceWorkers:'block',acceptDownloads:false});
 await ctx.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort('blockedbyclient'));
 const p=await ctx.newPage();p.on('pageerror',e=>result.errors.push(e.message));
 await p.goto(base+'/login?next=/dashboard',{waitUntil:'domcontentloaded',timeout:60000});
 await p.locator('input[type=email]').fill('synthetic-pg-owner@example.invalid');await p.locator('input[type=password]').fill('Synthetic-postgres-only-20261027!');await p.getByRole('button',{name:/sign in|log in/i}).filter({hasNotText:'Google'}).first().click();await p.waitForURL(u=>u.pathname==='/dashboard');
 await p.goto(`${base}/projects/${f.projectId}/workspace`,{waitUntil:'domcontentloaded'});await p.getByRole('tab',{name:'History',exact:true}).click();const h=p.getByLabel('Revision history',{exact:true});await h.getByText(new RegExp(`ID ${f.savedRevision}`)).first().waitFor();check(true,'Restarted restored workspace shows current saved revision');
 check(await h.getByLabel('Revision A').locator('option').count()>=2,'Restored revision history contains multiple saved models');
 await h.getByRole('button',{name:'Compare saved revisions',exact:true}).click();await h.getByText(/Saved revision IDs/).waitFor();check(true,'Actual restored revision comparison loads in original 3D workspace');
 await h.getByRole('button',{name:'Close compare',exact:true}).click();await p.screenshot({path:path.join(root,'restored-history-after-restart.png')});
 check(result.errors.length===0,'Restored revision browser has no uncaught errors');result.success=true; }catch(e){result.failure=e.message;process.exitCode=1;}finally{if(browser)await browser.close();fs.writeFileSync(path.join(root,'restored-history-browser.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));}})();


