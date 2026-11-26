// Future approved guest-only browser source. No account, engineering or download actions.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {authorize, BASE, guestPath, invariant, digest, exclusiveJson} from './guest-guard.mjs';
const approval=authorize('observeHomepage');
invariant(approval.productionBuildAccepted===true&&approval.browserArtifactsAccepted===true,'Build/browser acceptance missing');
const exe=guestPath(BASE+'\\tools\\browsers\\chromium-1228\\chrome-win64\\chrome.exe');
invariant(/^[a-f0-9]{64}$/.test(approval.chromiumExeSha256||'')&&digest(fs.readFileSync(exe))===approval.chromiumExeSha256,'Unqualified Chromium identity');
const allowed=new Set(approval.staticRequestPaths||[]);
invariant(allowed.has('/')&&allowed.has('/local-api/api/auth/config')&&allowed.size>2,'Exact generated static URL allowlist required');
for(const p of allowed)invariant(typeof p==='string'&&p.startsWith('/')&&!p.startsWith('//')&&!p.includes('?'),'Invalid request allowlist');
const playwrightPath=guestPath(BASE+'\\app\\frontend\\node_modules\\playwright\\index.mjs');
const {chromium}=await import(pathToFileURL(playwrightPath).href);
const browser=await chromium.launch({executablePath:exe,headless:true,chromiumSandbox:true,timeout:30000});
const results=[],violations=[];
let failed=false;
try{
 for(const [width,height] of [[1280,900],[1600,900]]){
  invariant(Date.now()<Date.parse(approval.expiresUtc),'Approval expired');
  const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,isMobile:false,hasTouch:false,acceptDownloads:false,serviceWorkers:'block',permissions:[]});
  const result={width,height,status:'NOT_OBSERVED',hardwareAcceleration:'NOT_QUALIFIED',visualSceneAcceptance:'NOT_ACCEPTED'};
  results.push(result);
  try{
   // Observe real WebGL submissions, without reading Three internals or changing geometry.
   // A live context alone is not scene evidence. Submissions still require visual review.
   await context.addInitScript(()=>{
    const records=new WeakMap(),contexts=new WeakMap();
    const originalGetContext=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args){
     const gl=Reflect.apply(originalGetContext,this,[type,...args]);
     if(gl&&['webgl','experimental-webgl','webgl2'].includes(type)){
      if(!contexts.has(this)){
       const info={gl,type:type==='webgl2'?'WEBGL2':'WEBGL1',lossEvents:0,restoreEvents:0};contexts.set(this,info);
       this.addEventListener('webglcontextlost',()=>info.lossEvents++);
       this.addEventListener('webglcontextrestored',()=>info.restoreEvents++);
      }
     }
     return gl;
    };
    for(const name of ['WebGLRenderingContext','WebGL2RenderingContext']){
     const proto=globalThis[name]?.prototype;if(!proto)continue;
     for(const method of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){
      if(!Object.hasOwn(proto,method))continue;
      const original=proto[method];if(typeof original!=='function')continue;
      proto[method]=function(...args){
       const value=Reflect.apply(original,this,args);
       const record=records.get(this.canvas)??{drawCalls:0,positiveCountDraws:0};
       record.drawCalls++;const count=method.startsWith('drawArrays')?args[2]:args[1];
       if(count>0&&(!method.endsWith('Instanced')||args[method==='drawArraysInstanced'?3:4]>0))record.positiveCountDraws++;
       records.set(this.canvas,record);return value;
      };
     }
    }
    Object.defineProperty(window,'__struvoOfflineDrawEvidence',{value:canvas=>records.get(canvas)??{drawCalls:0,positiveCountDraws:0},writable:false});
    Object.defineProperty(window,'__struvoOfflineContextEvidence',{value:canvas=>{
     const info=contexts.get(canvas);
     return {contextType:info?.type??'NONE_OBSERVED',contextAvailable:!!info,contextLost:info?info.gl.isContextLost():null,lossEvents:info?.lossEvents??0,restoreEvents:info?.restoreEvents??0,bufferWidth:canvas.width,bufferHeight:canvas.height};
    },writable:false});
   });
   await context.route('**/*',async route=>{
    const r=route.request(),u=new URL(r.url());
    if(u.origin!=='http://127.0.0.1:3001'||r.method()!=='GET'||u.search||!allowed.has(u.pathname)){violations.push({category:'UNAPPROVED_REQUEST',method:r.method()});await route.abort('blockedbyclient');return;}
    await route.continue();
   });
   await context.routeWebSocket('**/*',socket=>{violations.push({category:'WEBSOCKET'});socket.close();});
   const page=await context.newPage();
   page.on('download',d=>{violations.push({category:'DOWNLOAD'});void d.cancel();});
   page.on('popup',popup=>{violations.push({category:'POPUP'});void popup.close();});
   page.on('pageerror',()=>violations.push({category:'PAGE_ERROR'}));
   await page.goto('http://127.0.0.1:3001/',{waitUntil:'networkidle',timeout:45000});
   invariant((await page.title()).includes('StruvoCivil'),'Wrong homepage title');
   // Source-defined passive hero, not an arbitrary canvas on another route.
   invariant(await page.locator('.geo-home[data-active-scene="0"]').count()===1,'Expected initial procedural homepage state absent');
   invariant(await page.locator('#earth h1').innerText().then(t=>/Model\.[\s\S]*Analyze\.[\s\S]*Design\./.test(t)),'Expected hero landmarks absent');
   const canvas=page.locator('.geo-persistent-scene canvas');await canvas.waitFor({state:'visible',timeout:15000});
   // Inspect the context created by the application; never create a new context to
   // manufacture success or misidentify an existing WebGL1 canvas as WebGL2 failure.
   const webgl=await canvas.evaluate(c=>window.__struvoOfflineContextEvidence(c));
   result.webgl=webgl;
   if(!webgl.contextAvailable||webgl.contextLost||webgl.bufferWidth<=0||webgl.bufferHeight<=0){result.status='WEBGL_UNAVAILABLE_OR_LOST';throw Error('Fallback/context failure is not rendering acceptance');}
   result.status='CONTEXT_INITIALIZED_NO_DRAW_EVIDENCE';
   await page.waitForFunction(()=>{const c=document.querySelector('.geo-persistent-scene canvas');return !!c&&window.__struvoOfflineDrawEvidence(c).positiveCountDraws>0;},{},{timeout:15000});
   result.drawEvidence=await canvas.evaluate(c=>window.__struvoOfflineDrawEvidence(c));
   result.webgl=await canvas.evaluate(c=>window.__struvoOfflineContextEvidence(c));
   if(result.webgl.contextLost||result.webgl.lossEvents>0){result.status='CONTEXT_LOSS_OBSERVED';throw Error('Context loss requires separate recovery qualification');}
   invariant(violations.length===0,'Passive observation violated request/action/error policy');
   invariant(Date.now()<Date.parse(approval.expiresUtc),'Approval expired');
   const screenshot=guestPath(path.join(BASE,'evidence',approval.runId,`homepage-${width}x${height}.png`));
   invariant(!fs.existsSync(screenshot),'Screenshot replay refused');await page.screenshot({path:screenshot,fullPage:false,timeout:15000});
   const sceneImage=guestPath(path.join(BASE,'evidence',approval.runId,`scene-${width}x${height}.png`));
   invariant(!fs.existsSync(sceneImage),'Scene screenshot replay refused');await canvas.screenshot({path:sceneImage,timeout:15000});
   result.screenshots=[screenshot,sceneImage].map(file=>({file:path.basename(file),sha256:digest(fs.readFileSync(file))}));
   result.webgl=await canvas.evaluate(c=>window.__struvoOfflineContextEvidence(c));
   if(result.webgl.contextLost||result.webgl.lossEvents>0){result.status='CONTEXT_LOSS_OBSERVED';throw Error('Context loss during screenshots');}
   result.status='DRAW_SUBMISSIONS_OBSERVED_VISUAL_REVIEW_PENDING';
   result.visualSceneAcceptance='INDEPENDENT_SCREENSHOT_REVIEW_REQUIRED';
   result.reviewRequirements=['Confirm nonblank procedural terrain/alignment and initial concept site agree with reviewed EngineeringTerrain scene source','Reject loading text, error/fallback graphic, uniform/blank canvas, wrong route or missing terrain','Review both full viewport and canvas crop at the stated desktop size; draw calls alone cannot prove visible geometry','Record reviewer identity, screenshot hashes and PASS/FAIL independently; no hardware GPU claim from this check'];
  }catch{failed=true;if(result.status==='NOT_OBSERVED')result.status='FAILED_OR_FALLBACK';result.failure='Rendering, request-policy or observation prerequisite failed; inspect bounded guest log and screenshots if present';}
  finally{await context.close();}
 }
}finally{await browser.close();}
exclusiveJson(path.join(BASE,'evidence',approval.runId,'desktop-observation.json'),{results,violations,status:failed||violations.length?'FAILED':'INDEPENDENT_VISUAL_REVIEW_PENDING',scope:'Passive root page only; no backend ownership/auth/engineering verification',osIsolationProven:false});
if(failed||violations.length)process.exitCode=1;
