// Temporary database, no production timetable changes, no camera or real push.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const path=require('node:path'),fs=require('node:fs');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',runId=randomUUID();
let browser,server,log='';const pause=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{try{
 server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId},stdio:['ignore','pipe','pipe']});
 server.stdout.on('data',d=>log+=d);server.stderr.on('data',d=>log+=d);
 browser=await chromium.launch({channel:'msedge',headless:true});const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});const page=await context.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 for(let n=0;n<60;n++){try{if((await(await page.request.get(origin+'/_test/id')).json()).id===runId)break;}catch{}await pause(200);}
 expect((await(await page.request.get(origin+'/_test/id')).json()).id).toBe(runId);
 await page.goto(origin);await page.locator('#login-form [name=password]').fill('test-password-only-123');await page.locator('#login-form button').click();await expect(page.locator('#workspace')).toBeVisible();
 const group=(await(await page.request.post(origin+'/api/groups',{headers:{Origin:origin},data:{name:'146'}})).json()).id;
 await page.reload();await page.locator('.sidebar [data-tab=schedule]').click();
 const form=page.locator('#shift-form'),preview=page.locator('#shift-preview');
 await expect(preview.locator('.shift-preview-lesson')).toHaveCount(3);await expect(preview).toContainText('08:00 — 09:30');await expect(preview).toContainText('11:20 — 12:50');
 await expect(page.locator('#shift-save')).toBeDisabled();
 await form.locator('[name=group_id]').selectOption(String(group));await form.locator('[name=room]').fill('218');
 await form.locator('[data-shift=afternoon]').click();await expect(preview).toContainText('13:00 — 14:30');await expect(preview).toContainText('16:20 — 17:50');
 await form.locator('[name=lessons_count]').fill('2');await expect(preview.locator('.shift-preview-lesson')).toHaveCount(2);await expect(form.locator('[data-shift=afternoon]')).toHaveAttribute('aria-pressed','false');
 await form.locator('[data-shift=afternoon]').click();await page.locator('#shift-today').click();await expect(form.locator('[data-weekday][aria-pressed=true]')).toHaveCount(1);
 fs.mkdirSync(path.join(root,'reports'),{recursive:true});
 for(const lang of ['ru','kk']){
  await page.locator('#language-select').selectOption(lang);
  for(const theme of ['dark','light']){
   if(await page.locator('html').getAttribute('data-theme')!==theme)await page.locator('#theme-toggle').click();
   for(const width of [375,768,1366]){
    await page.setViewportSize({width,height:width===375?812:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    const dayGeometry=await form.locator('[data-weekday]').evaluateAll(nodes=>nodes.map(n=>n.getBoundingClientRect().top));
    expect(Math.max(...dayGeometry)-Math.min(...dayGeometry),'Weekdays should remain one compact row').toBeLessThan(1);
    await expect(form.locator('[name=room]')).toHaveValue('218');await expect(preview).toContainText('16:20 — 17:50');
    await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo({top:0,behavior:'instant'});});
    await page.screenshot({path:path.join(root,`reports/schedule-template-${lang}-${theme}-${width}-synthetic.png`),fullPage:true});
   }
  }
 }
 await page.locator('#language-select').selectOption('ru');await page.locator('#shift-save').click();await expect(page.locator('#shift-status')).toContainText('Добавлено пар: 3.');
 await expect(page.locator('#schedule-list .schedule-row')).toHaveCount(3);
 await page.locator('#shift-save').click();await expect(page.locator('#shift-status')).toContainText('Уже были в расписании: 3.');
 await expect(page.locator('#schedule-list .schedule-row')).toHaveCount(3);
 await page.locator('#language-select').selectOption('kk');await expect(page.locator('#shift-status')).toContainText('Қосылған сабақтар: 0.');await page.locator('#language-select').selectOption('ru');
 await form.locator('[name=start]').fill('14:00');await page.locator('#shift-save').click();await expect(page.locator('#shift-status')).toContainText('уже заняты');await expect(page.locator('#schedule-list .schedule-row')).toHaveCount(3);
 await form.locator('[name=start]').fill('23:00');await expect(page.locator('#shift-save')).toBeDisabled();await expect(page.locator('#shift-missing')).toContainText('до полуночи');
 expect(errors).toEqual([]);console.log('Schedule template passed: presets/preview, 12 RU/KK theme/viewport layouts, preserved edits, atomic save, repeat skips duplicates, conflict keeps existing, midnight blocked. Synthetic database only.');
 }catch(e){console.error(e);console.error(log.slice(-1800));process.exitCode=1;}
 finally{await browser?.close();if(server){try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}}
})();
