const fs=require('node:fs'),path=require('node:path');
const repo=path.resolve(__dirname,'..'),out=path.join(repo,'.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47'),base='http://127.0.0.1:3048';
const {chromium}=require(path.join(repo,'frontend/node_modules/playwright-core'));
const fixture=JSON.parse(fs.readFileSync(path.join(out,'pilot-http-fixture.json'),'utf8'));
const result={at:new Date().toISOString(),scope:'Original Chrome UI, local JWT, new disposable PostgreSQL; conceptual test geometry',checks:[],errors:[],blocked:[]};let browser,page;
function check(ok,name){result.checks.push({name,pass:!!ok});if(!ok)throw Error(name)}
(async()=>{try{
 const owned=JSON.parse(fs.readFileSync(path.join(out,'owned-processes.json'),'utf8'));
 const response=await fetch(base+'/local-api/api/health',{signal:AbortSignal.timeout(10000)});
 check(response.ok&&response.headers.get('x-struvocivil-local-instance')===owned[0].instance,'Browser target is exact PostgreSQL trial instance');
 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:false,chromiumSandbox:true,ignoreDefaultArgs:['--enable-unsafe-swiftshader','--unsafely-disable-devtools-self-xss-warnings','--disable-client-side-phishing-detection','--disable-ipc-flooding-protection','--disable-popup-blocking'],env:{SystemRoot:process.env.SystemRoot,WINDIR:process.env.WINDIR,TEMP:path.join(out,'temp'),TMP:path.join(out,'temp')}});
 const context=await browser.newContext({viewport:{width:1600,height:900},serviceWorkers:'block',acceptDownloads:false});
 await context.route('**/*',route=>{const u=new URL(route.request().url());if([base,'http://127.0.0.1:8048'].includes(u.origin))return route.continue();result.blocked.push(u.origin+u.pathname);return route.abort('blockedbyclient')});
 await context.addInitScript(()=>{window.__pgGraphics={contexts:[],draws:0};const get=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(kind,...args){const gl=get.call(this,kind,...args);if(gl&&['webgl','webgl2'].includes(kind)){const ext=gl.getExtension('WEBGL_debug_renderer_info');window.__pgGraphics.contexts.push({kind,renderer:ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)})}return gl};for(const type of ['WebGLRenderingContext','WebGL2RenderingContext']){const p=window[type]?.prototype;if(p)for(const name of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){const fn=p[name];if(fn)p[name]=function(...args){window.__pgGraphics.draws++;return fn.apply(this,args)}}}});
 page=await context.newPage();page.on('pageerror',e=>result.errors.push(e.message));page.on('dialog',d=>d.accept());
 await page.goto(base,{waitUntil:'domcontentloaded',timeout:60000});await page.getByRole('heading',{name:/Model/}).first().waitFor({timeout:30000});check((await page.title()).includes('StruvoCivil'),'Original homepage branding renders');
 await page.goto(base+'/login?next='+encodeURIComponent(`/projects/${fixture.projectId}/workspace`),{waitUntil:'domcontentloaded'});
 await page.locator('input[type=email]').fill('synthetic-pg-owner@example.invalid');await page.locator('input[type=password]').fill('Synthetic-postgres-only-20261027!');await page.getByRole('button',{name:/sign in|log in/i}).filter({hasNotText:'Google'}).first().click();await page.waitForURL(u=>!u.pathname.startsWith('/login'),{timeout:20000});
 await page.getByRole('tab',{name:'Layers',exact:true}).click();await page.getByRole('button',{name:/^SYNTHETIC concurrent [AB]$/}).click();await page.getByRole('tab',{name:'Inspect',exact:true}).click();
 const width=page.getByLabel('Dimensions · metres X');await width.waitFor({timeout:30000});const priorWidth=Number(await width.inputValue());check(priorWidth===(fixture.width??.55),'PostgreSQL saved component identity and dimension appear in inspector');const target=Number((priorWidth+.05).toFixed(4));
 const token=await page.evaluate(()=>localStorage.getItem('geoai_access_token'));
 const read=async()=>{const r=await fetch('http://127.0.0.1:8048/api'+fixture.revs+'/latest',{headers:{Authorization:'Bearer '+token}});if(!r.ok)throw Error('Saved-state read failed');return r.json()};
 const before=await read();await width.fill(String(target));await width.press('Tab');await page.getByRole('button',{name:'Preview',exact:true}).click();await page.getByText('Edit preview · not applied',{exact:true}).waitFor();check((await read()).id===before.id,'Rendered inspector Preview does not Save');
 await page.getByRole('button',{name:'Apply',exact:true}).click();check((await read()).id===before.id,'Explicit Apply affects draft while PostgreSQL revision remains unchanged');
 const saving=page.waitForResponse(r=>r.url().endsWith(fixture.revs)&&r.request().method()==='POST');await page.getByRole('button',{name:'Save model',exact:true}).click();const sr=await saving,saved=await sr.json();check(sr.status()===200&&saved.id!==before.id&&saved.document.components[0].geometry.size[0]===target,'Original editor explicit Save persists exact edited dimension to PostgreSQL');
 await page.getByRole('button',{name:'Save model',exact:true}).waitFor();await page.getByRole('button',{name:'Fit All',exact:true}).click();await page.waitForTimeout(2500);
 await page.screenshot({path:path.join(out,'pilot-workspace-1600.png')});
 result.renderer=await page.evaluate(()=>window.__pgGraphics);check(result.renderer.draws>0&&result.renderer.contexts.some(c=>c.kind==='webgl2'),'Original 3D workspace submits real WebGL2 draws');check(result.renderer.contexts.some(c=>/NVIDIA.*RTX\s*3050/i.test(c.renderer)&&!/SwiftShader/i.test(c.renderer)),'Chrome reports NVIDIA RTX 3050 hardware renderer');
 await page.setViewportSize({width:1280,height:900});await page.screenshot({path:path.join(out,'pilot-workspace-1280.png')});check(await page.getByRole('button',{name:'Save model',exact:true}).isVisible(),'Editor Save control remains visible at 1280 by 900');
 await page.reload({waitUntil:'domcontentloaded'});await page.getByRole('tab',{name:'Layers',exact:true}).click();await page.getByRole('button',{name:/^SYNTHETIC concurrent [AB]$/}).click();await page.getByRole('tab',{name:'Inspect',exact:true}).click();await page.getByLabel('Dimensions · metres X').waitFor();check(Number(await page.getByLabel('Dimensions · metres X').inputValue())===target,'Full browser reload reopens exact saved PostgreSQL geometry');
 check(!result.errors.length,'No uncaught browser errors');result.savedRevision=saved.id;result.success=true;
 // Keep restart assertions bound to the browser's explicit Save acknowledgment.
 fixture.savedRevision=saved.id;fixture.width=target;const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;fixture.digest=require('node:crypto').createHash('sha256').update(JSON.stringify(canonical((await read()).document))).digest('hex');
 fixture.pdf=fixture.pdf.replace(/revision_id=\d+/,`revision_id=${saved.id}`);fs.writeFileSync(path.join(out,'pilot-http-fixture.json'),JSON.stringify(fixture,null,2));
}catch(e){result.success=false;result.failure=e.message;process.exitCode=1;if(page)try{result.failureText=(await page.locator('body').innerText()).slice(0,7000);await page.screenshot({path:path.join(out,'pilot-browser-failure.png')})}catch{}}
finally{if(browser)await browser.close();fs.writeFileSync(path.join(out,'pilot-browser-results.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));}})();




