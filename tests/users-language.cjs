// Real UI/API integration on a disposable database, fake vision and a solid canvas.
// Never connects to production, a physical camera or an external push service.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID,createECDH}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',runId=randomUUID();
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let server,browser,serverLog='';
const errors=[],requests=[];

async function json(page,method,url,data,extraHeaders={}){
  const response=await page.request.fetch(origin+url,{method,headers:{Origin:origin,...extraHeaders},data});
  expect(response.ok(),`${method} ${url}: ${response.status()} ${await response.text()}`).toBe(true);
  return response.json();
}
async function setLanguage(page,language){
  await page.locator('#language-select').selectOption(language);
  await expect(page.locator('html')).toHaveAttribute('lang',language);
  await expect(page.locator('#language-select')).toHaveValue(language);
}
async function translate(page,source,params={}){
  return page.evaluate(async({source,params})=>{const {t}=await import('/static/i18n.js');return t(source,params);},{source,params});
}
async function login(page,name,password){
  const form=page.locator('#login-form');
  await form.locator('[name=login]').fill(name);
  await form.locator('[name=password]').fill(password);
  await form.locator('button').click();
}
async function navigate(page,tab){
  if(page.viewportSize().width<=900)await page.locator('#admin-menu-toggle').click();
  await page.locator('.sidebar [data-tab="'+tab+'"]').click();
  await expect(page.locator('[data-panel="'+tab+'"]')).toBeVisible();
}
async function noOverflow(page){
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  const overlap=await page.locator('.app-header').evaluate(header=>{
    const items=[...header.children].filter(e=>!e.hidden&&e.getBoundingClientRect().width>0),pairs=[];
    for(let i=0;i<items.length;i++)for(let j=i+1;j<items.length;j++){
      const a=items[i].getBoundingClientRect(),b=items[j].getBoundingClientRect();
      if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)pairs.push([items[i].id,items[j].id]);
    }return pairs;
  });expect(overlap,'Header controls must not overlap').toEqual([]);
}
async function screenshot(page,name){
  // Full-page screenshots otherwise pin a sticky header at the old document scroll offset.
  await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo({top:0,left:0,behavior:'instant'});});
  await delay(120);
  await page.screenshot({path:path.join(root,'reports',name),fullPage:true});
}

(async()=>{
  try{
    if(!fs.existsSync(path.join(root,'web/i18n.js')))throw new Error('i18n.js is not ready; refuse to start the temporary test server.');
    server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId},stdio:['ignore','pipe','pipe']});
    server.stdout.on('data',data=>serverLog+=data);server.stderr.on('data',data=>serverLog+=data);
    browser=await chromium.launch({channel:'msedge',headless:true});
    const adminContext=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});
    const admin=await adminContext.newPage();admin.on('pageerror',error=>errors.push(error.message));
    for(let i=0;i<70;i++){
      try{const response=await admin.request.get(origin+'/_test/id');if(response.ok()&&(await response.json()).id===runId)break;}catch{}
      await delay(200);
    }
    expect((await(await admin.request.get(origin+'/_test/id')).json()).id,'Refuse to use another server or production data').toBe(runId);
    await admin.goto(origin);
    expect((await admin.request.get(origin+'/api/persons')).status()).toBe(401);
    const loginForm=admin.locator('#login-form');
    await loginForm.locator('[name=login]').fill('admin');
    await loginForm.locator('[name=password]').fill('draft-before-login');
    await setLanguage(admin,'kk');
    await expect(loginForm.locator('[name=login]')).toHaveValue('admin');
    await expect(loginForm.locator('[name=password]')).toHaveValue('draft-before-login');
    await expect(loginForm.locator('button')).toHaveText(await translate(admin,'Войти'));
    await setLanguage(admin,'ru');
    await expect(loginForm.locator('[name=password]')).toHaveValue('draft-before-login');
    await setLanguage(admin,'kk');await admin.reload();
    await expect(admin.locator('#language-select')).toHaveValue('kk');
    await expect(admin.locator('html')).toHaveAttribute('lang','kk');
    await setLanguage(admin,'ru');
    await login(admin,'admin','test-password-only-123');
    await expect(admin.locator('#workspace')).toBeVisible();

    const firstGroup=await json(admin,'POST','/api/groups',{name:'ИС-21'});
    const secondGroup=await json(admin,'POST','/api/groups',{name:'ИС-22'});
    const image=Buffer.from(await admin.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=400;canvas.height=400;const context=canvas.getContext('2d');context.fillStyle='#607b99';context.fillRect(0,0,400,400);return canvas.toDataURL('image/jpeg').split(',')[1];}),'base64');
    const draft=await json(admin,'POST','/api/enroll/start',{surname:'Тестов',first_name:'Алексей',group_id:firstGroup.id,consent:true,retention_years:1});
    let complete=false;
    for(let i=0;i<100&&!complete;i++){
      const response=await admin.request.post(origin+'/api/enroll/'+draft.enrollment_id+'/sample',{headers:{Origin:origin,'Content-Type':'image/jpeg'},data:image});
      expect(response.ok(),await response.text()).toBe(true);complete=(await response.json()).complete;
      if(!complete)await delay(160);
    }
    expect(complete,'Five-pose fake camera registration completes all 10 samples').toBe(true);
    const student=await json(admin,'POST','/api/enroll/'+draft.enrollment_id+'/finish',{});
    await admin.reload();await expect(admin.locator('#workspace')).toBeVisible();
    await navigate(admin,'accounts');
    const form=admin.locator('#account-form'),scope=admin.locator('#account-scope');
    await form.locator('[name=name]').fill('Куратор проверки');
    await form.locator('[name=login]').fill('curator.language');
    await form.locator('[name=password]').fill('curator-language-only-123');
    await form.locator('[name=role]').selectOption('teacher');
    await scope.getByRole('button',{name:'ИС-21',exact:true}).click();
    await scope.getByRole('button',{name:'ИС-22',exact:true}).click();
    await setLanguage(admin,'kk');
    await expect(form.locator('[name=name]')).toHaveValue('Куратор проверки');
    await expect(form.locator('[name=login]')).toHaveValue('curator.language');
    await expect(form.locator('[name=password]')).toHaveValue('curator-language-only-123');
    await expect(scope.locator('[aria-pressed=true]')).toHaveCount(2);
    await expect(scope.locator('.group-picker-count')).not.toContainText('Выбрано');
    await expect(admin.locator('.sidebar [data-tab=accounts]')).toHaveText(await translate(admin,'Пользователи'));
    await setLanguage(admin,'ru');
    await expect(scope.locator('[aria-pressed=true]')).toHaveCount(2);
    await form.locator('button.primary').click();
    await expect(admin.locator('#account-list')).toContainText('Куратор проверки');
    const credentials=admin.locator('#account-credentials');
    await expect(credentials).toContainText('curator.language');
    await expect(credentials).toContainText('curator-language-only-123');
    await setLanguage(admin,'kk');
    await expect(credentials).toContainText('curator.language');
    await expect(credentials).toContainText('curator-language-only-123');
    await setLanguage(admin,'ru');
    await expect(credentials).toContainText('curator-language-only-123');

    await form.locator('[name=name]').fill('Родитель проверки');
    await form.locator('[name=login]').fill('parent.language');
    await form.locator('[name=password]').fill('parent-language-only-123');
    await form.locator('[name=role]').selectOption('parent');
    await expect(scope).toHaveAttribute('aria-label','Дети');
    await scope.getByRole('button',{name:'Тестов Алексей',exact:true}).click();
    await setLanguage(admin,'kk');
    await expect(form.locator('[name=role]')).toHaveValue('parent');
    await expect(scope.locator('[aria-pressed=true]')).toHaveCount(1);
    await expect(scope.locator('.group-picker-label')).toHaveText(await translate(admin,'Дети'));
    await expect(form.locator('[name=password]')).toHaveValue('parent-language-only-123');
    await form.locator('button.primary').click();
    await expect(admin.locator('#account-list')).toContainText('Родитель проверки');
    await expect(credentials).toContainText('parent.language');
    await expect(credentials).toContainText('parent-language-only-123');
    await noOverflow(admin);
    const created=await json(admin,'GET','/api/accounts');
    const curator=created.find(account=>account.login==='curator.language');
    const parentAccount=created.find(account=>account.login==='parent.language');
    expect(curator.groups.map(group=>group.id).sort()).toEqual([firstGroup.id,secondGroup.id].sort());
    expect(parentAccount.people.map(person=>person.id)).toEqual([student.id]);
    expect(parentAccount.groups).toEqual([]);
    expect(created.every(account=>!('password' in account))).toBe(true);
    fs.mkdirSync(path.join(root,'reports'),{recursive:true});
    await expect(admin.locator('#message')).toHaveText('',{timeout:6500});
    await screenshot(admin,'users-kk-desktop-synthetic.png');
    await admin.setViewportSize({width:375,height:812});await noOverflow(admin);
    await screenshot(admin,'users-kk-mobile-synthetic.png');
    await admin.setViewportSize({width:1366,height:900});

    const parentContext=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:375,height:812}});
    const parent=await parentContext.newPage();parent.on('pageerror',error=>errors.push(error.message));
    parent.on('request',request=>{if(request.url().startsWith(origin+'/api/'))requests.push(new URL(request.url()).pathname);});
    await parent.goto(origin);await setLanguage(parent,'kk');
    await login(parent,'parent.language','parent-language-only-123');
    await expect(parent.locator('#parent-workspace')).toBeVisible();
    await expect(parent.locator('#workspace')).toBeHidden();
    await expect(parent.locator('#recipient-workspace')).toBeHidden();
    await expect(parent.locator('#report-workspace')).toBeHidden();
    await expect(parent.locator('#parent-children')).toContainText('Тестов Алексей');
    await expect(parent.locator('#parent-children')).toContainText('ИС-21');
    expect(requests.some(url=>url.startsWith('/api/attendance')||url.startsWith('/api/reports')||url.startsWith('/api/push')),'Parent UI never requests curator features').toBe(false);
    for(const url of ['/api/persons','/api/cameras','/api/accounts','/api/attendance?group_id='+firstGroup.id])expect((await parent.request.get(origin+url)).status(),url).toBe(403);
    const pushKey=createECDH('prime256v1');pushKey.generateKeys();
    const forbiddenSubscription={endpoint:'https://fcm.googleapis.com/wp/synthetic-parent-auth-check',keys:{p256dh:pushKey.getPublicKey().toString('base64url'),auth:Buffer.from('0123456789abcdef').toString('base64url')}};
    expect((await parent.request.post(origin+'/api/push/subscribe',{headers:{Origin:origin},data:forbiddenSubscription})).status()).toBe(403);
    const parentMe=await json(parent,'GET','/api/me');
    expect(Object.keys(parentMe).sort()).toEqual(['login','name','role']);
    let portal=await json(parent,'GET','/api/portal');
    expect(portal.people.map(person=>person.id)).toEqual([student.id]);
    expect(portal.groups).toEqual([]);

    // Real API recognition in another group's classroom must remain visible to
    // the curator, without counting it as attendance in the student's own class.
    const foreignCamera=await json(admin,'POST','/api/cameras',{name:'Synthetic foreign classroom',room:'204',group_id:secondGroup.id});
    const foreignDevice=await json(admin,'POST','/api/camera/activate',{code:foreignCamera.activation_path.split('/').at(-1)});
    let foreignRecognized=false;
    for(let i=0;i<6&&!foreignRecognized;i++){
      const response=await admin.request.post(origin+'/api/camera/frame',{headers:{Origin:origin,Authorization:'Bearer '+foreignDevice.device_token,'Content-Type':'image/jpeg'},data:image});
      expect(response.ok(),await response.text()).toBe(true);
      foreignRecognized=(await response.json()).faces?.some(face=>face.observation_ok&&face.person_id===student.id);
      if(!foreignRecognized)await delay(180);
    }
    expect(foreignRecognized).toBe(true);
    const curatorContext=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});
    const curatorPage=await curatorContext.newPage();curatorPage.on('pageerror',error=>errors.push(error.message));
    await curatorPage.goto(origin);await login(curatorPage,'curator.language','curator-language-only-123');
    await expect(curatorPage.locator('#recipient-workspace')).toBeVisible();
    await curatorPage.locator('#attendance-group').selectOption(String(firstGroup.id));
    const studentRow=curatorPage.locator('#attendance-roster tr[data-person-id="'+student.id+'"]');
    await expect(studentRow.locator('.observation-elsewhere')).toHaveText('Замечен в другом кабинете');
    await expect(studentRow.locator('.attendance-observation')).toContainText('Кабинет: 204');
    await expect(studentRow.locator('.attendance-observation time')).not.toHaveText('—');
    await expect(studentRow.locator('td').nth(2)).toHaveText('—');
    await expect(curatorPage.locator('#recipient-stats [data-kind=present] strong')).toHaveText('0');
    await expect(curatorPage.locator('#lesson-status')).toContainText('К этой группе не привязана камера');
    const attendance=await json(curatorPage,'GET','/api/attendance?group_id='+firstGroup.id);
    expect(attendance.people[0].first_seen).toBeNull();expect(attendance.people[0].observation_elsewhere).toBe(true);
    for(const lang of ['ru','kk']){
      await setLanguage(curatorPage,lang);
      await expect(studentRow.locator('.observation-elsewhere')).toHaveText(await translate(curatorPage,'Замечен в другом кабинете'));
      for(const theme of ['dark','light']){
        if(await curatorPage.locator('html').getAttribute('data-theme')!==theme)await curatorPage.locator('#theme-toggle').click();
        for(const width of [375,768,1366]){
          await curatorPage.setViewportSize({width,height:width===375?812:900});await noOverflow(curatorPage);
          await screenshot(curatorPage,'curator-observations-'+lang+'-'+theme+'-'+width+'-synthetic.png');
        }
      }
    }

    // A camera sighting reaches the own curator even in a foreign room and has
    // a working unread badge, read action, swipe/delete and clear-all API.
    await setLanguage(curatorPage,'ru');
    await expect(curatorPage.locator('#notice-badge')).toContainText('2'); // Sighting + distinct wrong-room alert.
    await curatorPage.locator('#notice-badge').click();
    const sighting=curatorPage.locator('#recipient-notifications .curator-notice').filter({hasText:'Ученик замечен'});
    await expect(sighting).toContainText('Тестов Алексей');
    await screenshot(curatorPage,'curator-sighting-notification-synthetic.png');
    await sighting.getByRole('button',{name:'Прочитано',exact:true}).click();
    await expect(sighting).not.toHaveClass(/unread/);
    await sighting.getByRole('button',{name:'Удалить уведомление: Ученик замечен',exact:true}).click();
    await expect(sighting).toHaveCount(0);
    await curatorPage.locator('#notice-clear').click();
    await expect(curatorPage.locator('#recipient-notifications')).toContainText('Всё спокойно');
    await curatorPage.locator('#notice-panel-close').click();

    const camera=await json(admin,'POST','/api/cameras',{name:'Synthetic classroom',room:'203',group_id:firstGroup.id});
    const code=camera.activation_path.split('/').at(-1);
    const device=await json(admin,'POST','/api/camera/activate',{code});
    let recognized=false;
    for(let i=0;i<6&&!recognized;i++){
      const response=await admin.request.post(origin+'/api/camera/frame',{headers:{Origin:origin,Authorization:'Bearer '+device.device_token,'Content-Type':'image/jpeg'},data:image});
      expect(response.ok(),await response.text()).toBe(true);const body=await response.json();recognized=body.faces?.some(face=>face.status==='recognized'&&face.person_id===student.id);
      if(!recognized)await delay(180);
    }
    expect(recognized,'Fake camera confirms the registered person, preserving normal recognition checks').toBe(true);
    const ownAttendance=await json(curatorPage,'GET','/api/attendance?group_id='+firstGroup.id);
    expect(ownAttendance.people[0].first_seen).not.toBeNull();
    expect(ownAttendance.people[0].status).toBe('present');
    const ownPortal=await json(curatorPage,'GET','/api/portal');
    expect(ownPortal.notifications.filter(n=>n.kind==='sighting')).toHaveLength(1);
    expect(ownPortal.notifications.filter(n=>n.kind==='arrived')).toHaveLength(0);
    const tomorrow=(new Date(Date.now()+5*3600000).getUTCDay()+6+1)%7;
    await json(admin,'POST','/api/schedules',{group_id:firstGroup.id,weekday:tomorrow,title:'Математика',room:'203',start:'09:00',end:'10:30'});
    await json(admin,'POST','/api/schedules',{group_id:secondGroup.id,weekday:tomorrow,title:'Физика',room:'204',start:'09:00',end:'10:30'});
    await curatorPage.locator('.curator-nav [data-curator-tab=schedule]').click();await curatorPage.locator('#curator-schedule-picker input').fill(new Date(Date.now()+5*3600000+86400000).toISOString().slice(0,10));
    await expect(curatorPage.locator('#curator-schedule-list')).toContainText('Математика');
    await expect(curatorPage.locator('#curator-schedule-list')).toContainText('203');
    await expect(curatorPage.locator('#curator-schedule-list')).not.toContainText('Физика');
    expect(await curatorPage.locator('#curator-schedule-list .timetable-lesson').evaluate(day=>day.getBoundingClientRect().height)).toBeLessThan(180);
    await curatorPage.locator('#attendance-group').selectOption(String(secondGroup.id));
    await expect(curatorPage.locator('#curator-schedule-list')).toContainText('Физика');
    await expect(curatorPage.locator('#curator-schedule-list')).not.toContainText('Математика');
    await screenshot(curatorPage,'curator-schedule-desktop-synthetic.png');
    await curatorPage.locator('.curator-nav [data-curator-tab=reports]').click();
    await expect(curatorPage.locator('#report-workspace')).toBeVisible();
    await expect(curatorPage.locator('#report-group')).toHaveValue(String(secondGroup.id));
    await curatorPage.locator('#attendance-group').selectOption(String(firstGroup.id));
    await expect(curatorPage.locator('#attendance-group')).toHaveValue(String(firstGroup.id));
    await screenshot(curatorPage,'curator-reports-desktop-synthetic.png');
    await curatorPage.setViewportSize({width:375,height:812});
    for(const tab of ['attendance','schedule','reports','notifications']){
      await curatorPage.locator('#curator-mobile-nav [data-curator-tab='+tab+']').click();
      await expect(curatorPage.locator('[data-curator-view='+tab+']')).toBeVisible();await noOverflow(curatorPage);
      expect(await curatorPage.locator('#curator-mobile-nav button>span:not(.curator-nav-icon)').evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1))).toBe(true);
      await screenshot(curatorPage,'curator-'+tab+'-mobile-synthetic.png');
    }
    await expect(parent.locator('#parent-events')).toContainText('Тестов Алексей',{timeout:7000});
    await parent.locator('#notice-badge').click();
    await expect(parent.locator('#parent-notices')).toHaveAttribute('open','');
    await expect(parent.locator('#parent-notifications')).toContainText('Тестов Алексей');
    portal=await json(parent,'GET','/api/portal');
    expect(portal.notifications.length).toBeGreaterThan(0);
    expect(portal.events.every(event=>event.person_id===student.id&&!('camera' in event))).toBe(true);
    expect(portal.notifications.every(notice=>notice.person_id===student.id&&notice.source==='event')).toBe(true);
    await noOverflow(parent);
    await expect(parent.locator('#message')).toHaveText('',{timeout:6500});
    await screenshot(parent,'parent-kk-mobile-synthetic.png');
    await parent.setViewportSize({width:1366,height:900});await noOverflow(parent);
    await screenshot(parent,'parent-kk-desktop-synthetic.png');
    await parent.reload();await expect(parent.locator('#language-select')).toHaveValue('kk');
    await expect(parent.locator('#parent-workspace')).toBeVisible();
    await setLanguage(parent,'ru');await parent.locator('#notice-badge').click();
    const unread=await parent.locator('#parent-notifications .unread').count();
    for(let remaining=unread;remaining>0;remaining--){
      await parent.locator('#parent-notifications').getByRole('button',{name:'Отметить прочитанным',exact:true}).first().click();
      await expect(parent.locator('#parent-notifications .unread')).toHaveCount(remaining-1);
    }
    await parent.locator('#parent-notice-clear').click();
    await expect(parent.locator('#parent-notifications')).toContainText('Уведомлений пока нет');
    await parent.locator('#logout').click();await expect(parent.locator('#login-panel')).toBeVisible();
    await expect(parent.locator('#parent-workspace')).toBeHidden();
    expect((await parent.request.get(origin+'/api/portal')).status()).toBe(401);

    // Session loss must remove private data even if an edit dialog is in the top layer.
    await admin.bringToFront();await setLanguage(admin,'ru');await navigate(admin,'people');
    await admin.locator('#people-list').getByRole('button',{name:'Редактировать',exact:true}).click();
    await expect(admin.locator('.admin-person-dialog[open]')).toBeVisible();
    await expect(admin.locator('.admin-person-dialog [name=name]')).toHaveValue('Тестов Алексей');
    const logoutResponse=await admin.request.post(origin+'/api/auth/logout',{headers:{Origin:origin}});
    expect(logoutResponse.ok()).toBe(true);
    await expect(admin.locator('#login-panel')).toBeVisible({timeout:8000});
    await expect(admin.locator('dialog[open]')).toHaveCount(0);
    await expect(admin.locator('#people-list')).toBeEmpty();
    await expect(admin.locator('#account-list')).toBeEmpty();
    expect((await admin.request.get(origin+'/api/persons')).status()).toBe(401);
    expect(errors).toEqual([]);
    fs.writeFileSync(path.join(root,'reports/users-language-validation.json'),JSON.stringify({source:'Disposable database, synthetic solid canvas, FakeVision',languages:['kk','ru'],viewports:[375,1366],curatorGroups:2,parentChildren:1,parentEventNotification:true,parentRestrictedApi:true,formDraftsPreserved:true,credentialsUnchanged:true,expiredSessionClosesPrivateDialog:true,pageErrors:errors},null,2));
    console.log('Users/language passed: KK/RU before login + persistence, preserved form drafts/credentials/chips, curator two groups, parent one child, recognition event notification, scoped parent API, expired session closes private dialog, 375/1366 layouts. Synthetic data only.');
  }catch(error){console.error(error);console.error('Page errors:',errors);console.error(serverLog.slice(-3500));process.exitCode=1;}
  finally{
    await browser?.close();
    if(server){if(process.platform==='win32'){try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}else server.kill();}
  }
})();
