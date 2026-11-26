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
 await p.locator('input[type=email]').fill('synthetic-pg-foreign@example.invalid');await p.locator('input[type=password]').fill('Synthetic-postgres-only-20261027!');await p.getByRole('button',{name:/sign in|log in/i}).filter({hasNotText:'Google'}).first().click();await p.waitForURL(u=>u.pathname==='/dashboard');
 check(true,'Second disposable user logs in through original UI');
 const data=await p.evaluate(async id=>{const headers={Authorization:'Bearer '+localStorage.getItem('geoai_access_token')};const read=async url=>{const r=await fetch('/local-api/api'+url,{headers});return{status:r.status,data:r.ok?await r.json():null}};return{own:await read('/projects'),foreign:await read('/projects/'+id)};},f.projectId);
 check(data.own.status===200&&data.own.data.some(x=>x.name==='SYNTHETIC private pilot B'),'Second user sees its own disposable project');
 check(!data.own.data.some(x=>x.id===f.projectId)&&data.foreign.status===404,'Other user project omitted from list and denied by backend');
 check(result.errors.length===0,'Second-user UI has no uncaught errors');result.success=true;
 }catch(e){result.failure=e.message;process.exitCode=1;}finally{if(browser)await browser.close();fs.writeFileSync(path.join(root,'pilot-second-user-browser.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));}})();

