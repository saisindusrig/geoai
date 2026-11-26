const {chromium, expect} = require('../../frontend/node_modules/playwright/test');
const fs = require('node:fs');
const path = require('node:path');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try {
  const context=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce',serviceWorkers:'block'});
  await context.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(u.pathname.endsWith('/api/auth/config')) return route.fulfill({json:{mode:'local_development',password_login_allowed:true,firebase_project_id:null,firebase:{enabled:false,ready:false,code:'fixture',message:'Isolated fixture'}}});
   if(u.pathname.includes('/api/'))return route.fulfill({status:503,json:{detail:'Isolated browser test'}});
   return u.origin==='http://127.0.0.1:3149'?route.continue():route.abort();
  });
  const page=await context.newPage(), errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:3149/projects/999999/workspace?local=1');
  const canvas=page.locator('canvas'); await expect(canvas).toBeVisible({timeout:60000});
  await page.getByRole('button',{name:/^column/i}).click();
  await canvas.click({position:{x:380,y:360}});
  await expect(page.getByLabel('Component name')).toBeVisible();
  const initial=await page.getByLabel('Dimensions (m) Width',{exact:true}).inputValue();
  await page.getByLabel('Dimensions (m) Width',{exact:true}).fill('0.8');
  await page.getByLabel('Dimensions (m) Width',{exact:true}).press('Tab');
  await expect(page.getByLabel('Dimensions (m) Width',{exact:true})).toHaveValue('0.8');
  await page.getByRole('button',{name:'Undo',exact:true}).click();
  await expect(page.getByLabel('Dimensions (m) Width',{exact:true})).toHaveValue(initial);
  await page.getByRole('button',{name:'Redo',exact:true}).click();
  await expect(page.getByLabel('Dimensions (m) Width',{exact:true})).toHaveValue('0.8');
  await page.getByRole('button',{name:'Save locally',exact:true}).first().click();
  await page.screenshot({path:path.join(__dirname,'after-model-edit-1440.png')});
  const before=await canvas.screenshot();
  const box=await canvas.boundingBox();
  await page.mouse.move(box.x+500,box.y+300);await page.mouse.down();await page.mouse.move(box.x+570,box.y+330,{steps:12});await page.mouse.up();
  await page.waitForTimeout(600);
  const after=await canvas.screenshot();
  expect(before.equals(after)).toBe(false);
  const downloadPromise=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download backup'}).click();
  const download=await downloadPromise;await download.saveAs(path.join(__dirname,'synthetic-sandbox-backup.json'));
  await page.reload();await expect(canvas).toBeVisible({timeout:30000});
  const backup=JSON.parse(fs.readFileSync(path.join(__dirname,'synthetic-sandbox-backup.json'),'utf8'));
  expect(errors).toEqual([]);
  fs.writeFileSync(path.join(__dirname,'sandbox-results.json'),JSON.stringify({fixtureOnly:true,checks:['WebGL canvas visible','Place column','Edit width with keyboard confirmation','Undo restores width','Redo reapplies width','Save locally','Orbit changes rendered view','Backup exports valid JSON','Reload renders saved sandbox'],backupKeys:Object.keys(backup),errors},null,2));
  console.log('9 sandbox browser checks passed');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
