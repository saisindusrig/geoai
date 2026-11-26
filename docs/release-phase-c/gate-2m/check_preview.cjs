const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('../../../frontend/node_modules/@playwright/test');
const origin='http://127.0.0.1:3027',out='docs/release-phase-c/gate-2m';
(async()=>{const browser=await chromium.launch({channel:'chrome',ignoreDefaultArgs:['--no-sandbox','--enable-unsafe-swiftshader']});const results=[];
try{for(const width of [1280,390]){const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce',serviceWorkers:'block'});const errors=[],external=[],downloads=[];
page.on('pageerror',e=>errors.push(e.message));page.on('download',d=>downloads.push(d.suggestedFilename()));
await page.route('**/*',async route=>{const url=new URL(route.request().url());if(url.origin!==origin){external.push(url.origin);return route.abort()}return route.continue()});
for(const route of ['/','/login','/dashboard']){await page.goto(origin+route);await page.getByLabel('Fresh preview isolation',{exact:true}).waitFor();
 if(route==='/'){assert.equal(await page.title(),'StruvoCivil — Structural Engineering Software');await page.waitForTimeout(1000)}
 if(route==='/login'){await page.getByLabel('Inactive preview sign-in',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Continue with Google',exact:true}).isDisabled(),true);assert.equal(await page.getByRole('button',{name:'Sign in',exact:true}).isDisabled(),true);await page.waitForFunction(()=>getComputedStyle(document.querySelector('.auth-form-panel')).opacity==='1')}
 if(route==='/dashboard'){await page.waitForTimeout(1000);const text=await page.locator('body').innerText();assert.ok(/no projects|first project|new project|create.*project/i.test(text));assert.ok(!/Saved projects are unavailable/.test(text));assert.equal(new URL(page.url()).pathname,'/dashboard')}
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.screenshot({path:`${out}/fresh-${route==='/'?'home':route.slice(1)}-${width}.png`});
 results.push({width,route,freshBanner:true});}
assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert.deepEqual(downloads,[]);results.push({width,errors,external,downloads});await page.close();}
const request=await browser.newContext();const cases=[];
for(const [url,status,headers,method] of [
 ['/api/projects',200,{},'GET'],['/api/project-folders',200,{},'GET'],['/api/auth/config',200,{},'GET'],
 ['/api/projects/804',403,{},'GET'],['/files/projects/804/model.ifc',403,{},'GET'],['/api/auth/me',403,{Authorization:'Bearer synthetic-rejected-legacy-token'},'GET'],
 ['/api/projects',403,{'X-Mock-User-Id':'1'},'GET'],['/api/auth/login',403,{},'POST'],['/api/projects',403,{},'POST']]){
 const response=await request.request.fetch(origin+'/local-api'+url,{method,headers,maxRedirects:0});assert.equal(response.status(),status,url);const body=await response.json();
 if(url==='/api/projects'&&status===200)assert.deepEqual(body,[]);
 if(url==='/api/auth/config'){assert.equal(body.mode,'fresh_preview');assert.equal(body.firebase.enabled,false);assert.equal(body.password_login_allowed,false)}cases.push({url,method,status});}
results.push({essentialBoundaryCases:cases});fs.writeFileSync(`${out}/preview-checks.json`,JSON.stringify(results,null,2));
}finally{await browser.close()}})().catch(error=>{console.error(error);process.exitCode=1});
