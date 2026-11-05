// Isolated browser/API integration. Synthetic student and frames only.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',id=randomUUID();
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let server,browser,log='';const errors=[];
async function json(p,method,url,data){const r=await p.request.fetch(origin+url,{method,headers:{Origin:origin},data});expect(r.ok(),await r.text()).toBe(true);return r.json();}
async function login(p,name,password){await p.locator('#login-form [name=login]').fill(name);await p.locator('#login-form [name=password]').fill(password);await p.locator('#login-form button').click();}
(async()=>{try{
 server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:id},stdio:['ignore','pipe','pipe']});
 server.stdout.on('data',v=>log+=v);server.stderr.on('data',v=>log+=v);
 browser=await chromium.launch({channel:'msedge',headless:true});
 const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}}),p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
 for(let i=0;i<80;i++){try{const r=await p.request.get(origin+'/_test/id');if(r.ok()&&(await r.json()).id===id)break;}catch{}await delay(200);}
 expect((await(await p.request.get(origin+'/_test/id')).json()).id).toBe(id);
 await p.goto(origin);await login(p,'admin','test-password-only-123');await expect(p.locator('#workspace')).toBeVisible();
 const group=await json(p,'POST','/api/groups',{name:'ИС-21'}),other=await json(p,'POST','/api/groups',{name:'ИС-22'});
 const image=Buffer.from(await p.evaluate(()=>{const c=document.createElement('canvas');c.width=c.height=400;c.getContext('2d').fillRect(0,0,400,400);return c.toDataURL('image/jpeg').split(',')[1];}),'base64');
 const draft=await json(p,'POST','/api/enroll/start',{surname:'Үлгі',first_name:'Студент',group_id:group.id,consent:true,retention_years:1});let complete=false;
 for(let i=0;i<110&&!complete;i++){const r=await p.request.post(origin+'/api/enroll/'+draft.enrollment_id+'/sample',{headers:{Origin:origin,'Content-Type':'image/jpeg'},data:image});expect(r.ok(),await r.text()).toBe(true);complete=(await r.json()).complete;if(!complete)await delay(160);}
 expect(complete).toBe(true);await json(p,'POST','/api/enroll/'+draft.enrollment_id+'/finish',{});
 await json(p,'POST','/api/accounts',{login:'monthly.curator',name:'Үлгі куратор',role:'teacher',group_ids:[group.id],password:'monthly-test-only-123'});
 const fixture=await json(p,'POST','/_test/monthly',{});
 await p.reload();await p.locator('.sidebar [data-tab=reports]').click();await p.locator('[data-report-mode=monthly]').click();
 await p.locator('#report-group').selectOption(String(group.id));await p.locator('#monthly-form [name=month]').fill(fixture.month);await p.locator('#monthly-show').click();
 await expect(p.locator('#monthly-people')).toContainText('Үлгі Студент');await expect(p.locator('.monthly-unknown')).toHaveText('4 + ?');
 expect(await p.locator('#monthly-totals strong').allTextContents()).toEqual(['4','2','2','2']);
 const download=p.waitForEvent('download');await p.locator('#monthly-export').click();const file=await download;expect(file.suggestedFilename()).toBe('Сабаққа қатысу-'+fixture.month+'.xlsx');await file.saveAs(path.join(root,'reports/monthly-report-synthetic.xlsx'));
 for(const width of [1366,768,375]){
  await p.setViewportSize({width,height:900});
  for(const language of ['ru','kk']){await p.locator('#language-select').selectOption(language);for(const theme of ['dark','light']){
   await p.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
   expect(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'No page overflow').toBe(true);
   await p.evaluate(()=>window.scrollTo(0,0));await p.screenshot({path:path.join(root,`reports/monthly-admin-${language}-${theme}-${width}-synthetic.png`),fullPage:true});
  }}
 }
 await p.setViewportSize({width:1366,height:900});await p.locator('#logout').click();await login(p,'monthly.curator','monthly-test-only-123');await expect(p.locator('#recipient-workspace')).toBeVisible();
 await p.locator('.curator-sidebar [data-curator-tab=reports]').click();await p.locator('[data-report-mode=monthly]').click();await p.locator('#monthly-show').click();await expect(p.locator('#monthly-people')).toContainText('Үлгі Студент');
 expect(await p.locator('#report-group option').count()).toBe(1);expect((await p.request.get(origin+'/api/attendance/monthly?group_id='+other.id+'&month='+fixture.month)).status()).toBe(403);
 const curatorDownload=p.waitForEvent('download');await p.locator('#monthly-export').click();expect((await curatorDownload).suggestedFilename()).toContain(fixture.month);
 for(const width of [1366,375]){await p.setViewportSize({width,height:900});expect(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await p.evaluate(()=>window.scrollTo(0,0));await p.screenshot({path:path.join(root,`reports/monthly-curator-${width}-synthetic.png`),fullPage:true});}
 await p.locator('#logout').click();await expect(p.locator('#login-panel')).toBeVisible();expect((await p.request.get(origin+'/api/attendance/monthly.xlsx?group_id='+group.id+'&month='+fixture.month)).status()).toBe(401);await expect(p.locator('#monthly-people')).toBeEmpty();expect(errors).toEqual([]);
 console.log('Monthly reports passed: admin + curator, actual XLSX download, scoped groups, 45-minute units, uncertainty separated, RU/KK, dark/light, 375/768/1366, logout clears private data. Synthetic fixtures only.');
}catch(e){console.error(e);console.error(log.slice(-3500));process.exitCode=1;}finally{await browser?.close();if(server?.pid)try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}})();
