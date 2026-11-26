const {chromium,expect}=require('../../frontend/node_modules/playwright/test');
const fs=require('node:fs');const path=require('node:path');
(async()=>{
 const b=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try {
  const p=await b.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('console',m=>{if(m.type()==='error'&&/shader|WebGLProgram/i.test(m.text()))errors.push(m.text());});
  await p.goto('http://127.0.0.1:3047/',{waitUntil:'domcontentloaded'});
  await expect(p.locator('.geo-hero h1')).toBeVisible({timeout:60000});
  await expect(p.locator('canvas')).toBeVisible();await p.waitForTimeout(2500);
  await p.screenshot({path:path.join(__dirname,'home-scale-model-1440.png')});
  await p.locator('#projects').scrollIntoViewIfNeeded();await p.waitForTimeout(1500);
  await p.screenshot({path:path.join(__dirname,'home-scale-model-explorer.png')});
  await p.getByRole('tab',{name:/pipeline/i}).click();await p.waitForTimeout(800);
  await p.getByRole('tab',{name:/dam/i}).click();await p.waitForTimeout(800);
  await p.screenshot({path:path.join(__dirname,'home-scale-model-dam.png')});
  for(const width of [1280,390]){
   await p.setViewportSize({width,height:width===390?844:800});
   await p.locator('.geo-home').evaluate(el=>{el.scrollTop=0;});await p.waitForTimeout(1200);
   await p.screenshot({path:path.join(__dirname,`home-scale-model-${width}.png`)});
   expect(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  }
  expect(errors).toEqual([]);
  fs.writeFileSync(path.join(__dirname,'home-scene-results.json'),JSON.stringify({errors,checks:['Homepage WebGL rendered','No shader errors','Infrastructure tabs respond','No horizontal overflow at 1280 and 390'],widths:[1440,1280,390]},null,2));
  console.log('Homepage scene checks passed');
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
