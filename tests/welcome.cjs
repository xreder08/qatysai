// Disposable server, public login only. No real camera, accounts or student data.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const path=require('node:path'),fs=require('node:fs');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',runId=randomUUID();
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let browser,server,log='';
(async()=>{try{
 server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId},stdio:['ignore','pipe','pipe']});
 server.stdout.on('data',data=>log+=data);server.stderr.on('data',data=>log+=data);
 browser=await chromium.launch({channel:'msedge',headless:true});
 const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 for(let n=0;n<60;n++){try{if((await(await page.request.get(origin+'/_test/id')).json()).id===runId)break;}catch{}await delay(200);}
 expect((await(await page.request.get(origin+'/_test/id')).json()).id).toBe(runId);
 await page.goto(origin);await expect(page.locator('#login-view')).toBeVisible();
 await expect(page.locator('.welcome-visual img')).toBeVisible();
 expect(await page.locator('.welcome-visual img').evaluate(im=>im.complete&&im.naturalWidth===1536)).toBe(true);
 const imageResponse=await page.request.get(origin+'/static/assets/campus-welcome.webp');expect(imageResponse.status()).toBe(200);
 expect((await imageResponse.body()).length).toBeLessThan(200000);
 await page.locator('#login-form [name=login]').fill('draft-user');
 await page.locator('#login-form [name=password]').fill('draft-password');
 fs.mkdirSync(path.join(root,'reports'),{recursive:true});
 for(const lang of ['ru','kk']){
  await page.locator('#language-select').selectOption(lang);
  await expect(page.locator('html')).toHaveAttribute('lang',lang);
  await expect(page.locator('#login-form [name=login]')).toHaveValue('draft-user');
  await expect(page.locator('#login-form [name=password]')).toHaveValue('draft-password');
  if(lang==='kk')await expect(page.locator('.welcome-heading h1')).toContainText('Маңыздының бәрі');
  for(const theme of ['dark','light']){
   if(await page.locator('html').getAttribute('data-theme')!==theme)await page.locator('#theme-toggle').click();
   for(const width of [375,1366]){
    await page.setViewportSize({width,height:width===375?812:900});
    await expect(page.locator('.welcome-visual img')).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    expect(await page.locator('#login-form button').evaluate(button=>{const box=button.getBoundingClientRect();return box.width>200&&box.height>=44;})).toBe(true);
    if(width===375)expect(await page.locator('#login-form button').evaluate(button=>button.getBoundingClientRect().bottom<innerHeight)).toBe(true);
    await delay(800);await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:path.join(root,`reports/welcome-${lang}-${theme}-${width}.png`),fullPage:true});
   }
  }
 }
 await page.emulateMedia({reducedMotion:'reduce'});
 expect(await page.locator('#login-panel').evaluate(el=>getComputedStyle(el).animationName)).toBe('none');
 await page.locator('#signup-open').click();await expect(page.locator('#signup-view')).toBeVisible();
 await expect(page.locator('#signup-form [name=role]')).toBeVisible();
 await page.locator('#signup-back').click();await expect(page.locator('#login-form [name=login]')).toHaveValue('draft-user');
 await page.locator('#language-select').selectOption('ru');
 await page.locator('#login-form [name=password]').fill('wrong-test-password');
 await page.locator('#login-form button').click();await expect(page.locator('#message')).toContainText('Неверный');
 expect(errors).toEqual([]);
 console.log('Welcome passed: image loads locally (<200KB), 8 RU/KK dark/light desktop/mobile layouts, preserved drafts, reduced motion, signup switch, incorrect-password handling.');
 }catch(e){console.error(e);console.error(log.slice(-1800));process.exitCode=1;}
 finally{await browser?.close();if(server){try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}}
})();
