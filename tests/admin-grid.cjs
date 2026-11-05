// Redesign regression checks on a disposable database and generated camera image.
// This process never opens the running application or writes real face images.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const crypto=require('node:crypto'),path=require('node:path'),fs=require('node:fs');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',runId=crypto.randomUUID();
const server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{
  cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId},stdio:['ignore','pipe','pipe']
});
let serverLog='';server.stdout.on('data',d=>serverLog+=d);server.stderr.on('data',d=>serverLog+=d);
const sections=['observe','people','groups','events','cameras','reports','schedule','accounts','register'];
const results=[],dialogs=[];
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let browser,page;

async function api(method,url,data){
  const response=await page.request.fetch(origin+url,{method,headers:{Origin:origin},data});
  expect(response.ok(),`${method} ${url}: ${response.status()} ${await response.text()}`).toBe(true);
  return response.json();
}

async function navigate(tab){
  if((await page.viewportSize()).width<900){
    if(!(await page.locator('#admin-menu-toggle').getAttribute('aria-expanded')==='true'))
      await page.locator('#admin-menu-toggle').click();
  }
  await page.locator('.sidebar [data-tab="'+tab+'"]').click();
  await expect(page.locator('[data-panel="'+tab+'"]')).toBeVisible();
  if((await page.viewportSize()).width<900){
    await expect(page.locator('body')).not.toHaveClass(/admin-menu-open/);
    await expect(page.locator('.sidebar')).toBeHidden();
    expect(await page.locator('.sidebar').evaluate(e=>e.getBoundingClientRect().right),'Closed drawer stays off-screen').toBeLessThanOrEqual(1);
  }
}

async function layout(tab,width,theme){
  await navigate(tab);
  const metrics=await page.evaluate(()=>{
    const panel=[...document.querySelectorAll('[data-panel]')].find(e=>!e.hidden);
    const bounds=panel.getBoundingClientRect();
    const badIcons=[...document.querySelectorAll('.sidebar svg,.app-header svg,.person-actions svg')]
      .filter(e=>{const b=e.getBoundingClientRect();return b.width>48||b.height>48;}).length;
    const header=[...document.querySelector('.app-header').children].filter(e=>e.getBoundingClientRect().width>0&&!e.hidden);
    const headerOverlaps=[];
    for(let i=0;i<header.length;i++)for(let j=i+1;j<header.length;j++){
      const a=header[i].getBoundingClientRect(),b=header[j].getBoundingClientRect();
      if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)headerOverlaps.push([header[i].id||header[i].className,header[j].id||header[j].className]);
    }
    const navLabels=[...document.querySelectorAll('#admin-mobile-nav button>span')].filter(e=>e.getBoundingClientRect().width>0).map(e=>({size:parseFloat(getComputedStyle(e).fontSize),clipped:e.scrollWidth>e.clientWidth+1}));
    return {documentWidth:document.documentElement.scrollWidth,viewport:innerWidth,
      panelLeft:bounds.left,panelRight:bounds.right,badIcons,headerOverlaps,navLabels};
  });
  expect(metrics.documentWidth,`${tab}/${width}/${theme}: page scrolls horizontally`).toBeLessThanOrEqual(width+1);
  expect(metrics.panelLeft,`${tab}: left edge`).toBeGreaterThanOrEqual(-1);
  expect(metrics.panelRight,`${tab}: right edge`).toBeLessThanOrEqual(width+1);
  expect(metrics.badIcons,`${tab}: unconstrained interface icon`).toBe(0);
  expect(metrics.headerOverlaps,`${tab}/${width}: overlapping header controls`).toEqual([]);
  for(const label of metrics.navLabels){expect(label.size).toBeLessThanOrEqual(12);expect(label.clipped).toBe(false);}
  if(tab==='accounts'){
    const gaps=await page.locator('#account-form').evaluate(form=>[...form.querySelectorAll(':scope>label')].slice(1).map(label=>label.getBoundingClientRect().top-label.previousElementSibling.getBoundingClientRect().bottom));
    for(const gap of gaps)expect(gap,'Account form fields need breathing space').toBeGreaterThanOrEqual(12);
  }
  if(tab==='people'){
    const colors=await page.locator('#people-register').evaluate(e=>{
      const s=getComputedStyle(e);return {foreground:s.color,background:s.backgroundColor};
    });
    const luminance=color=>{
      const rgb=color.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);
      return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
    };
    const a=luminance(colors.foreground),b=luminance(colors.background);
    const contrast=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    expect(contrast,`Primary button text contrast ${width}/${theme}`).toBeGreaterThanOrEqual(4.5);
    metrics.primaryContrast=Number(contrast.toFixed(2));
  }
  results.push({tab,width,theme,...metrics});
  if(process.env.LAYOUT_CAPTURE_LABEL&&theme==='dark'){
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:path.join(root,'reports/layout-'+process.env.LAYOUT_CAPTURE_LABEL+'-'+tab+'-'+width+'.png'),fullPage:true});
  }
}

(async()=>{
  const errors=[];
  try{
    browser=await chromium.launch({channel:'msedge',headless:true});
    const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});
    page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
    for(let i=0;i<60;i++){
      try{const r=await page.request.get(origin+'/_test/id');if(r.ok()&&(await r.json()).id===runId)break;}catch{}
      await delay(200);
    }
    expect((await (await page.request.get(origin+'/_test/id')).json()).id,'Refuse to use another server').toBe(runId);
    await page.goto(origin);
    await page.getByLabel('Пароль',{exact:true}).fill('test-password-only-123');
    await page.getByRole('button',{name:'Войти',exact:true}).click();
    await expect(page.locator('body')).toHaveAttribute('data-role','admin');
    await expect(page.locator('#workspace')).toBeVisible();

    const group=await api('POST','/api/groups',{name:'ИС-21'});
    await api('POST','/api/groups',{name:'ИС-22'});
    await api('POST','/api/groups',{name:'ИС-23'});
    await api('POST','/api/cameras',{name:'Камера лаборатории',room:'203',group_id:group.id});
    await api('POST','/api/schedules',{group_id:group.id,weekday:0,title:'Математика',room:'203',start:'09:00',end:'10:00'});
    const image=Buffer.from(await page.evaluate(()=>{
      const c=document.createElement('canvas');c.width=256;c.height=256;
      c.getContext('2d').fillRect(0,0,256,256);return c.toDataURL('image/jpeg').split(',')[1];
    }),'base64');
    const draft=await api('POST','/api/enroll/start',{surname:'Тестов',first_name:'Александр',middle_name:'Александрович',consent:true,group_id:group.id,retention_years:1});
    let complete=false;
    for(let i=0;i<65&&!complete;i++){
      const r=await page.request.post(origin+'/api/enroll/'+draft.enrollment_id+'/sample',{headers:{Origin:origin,'Content-Type':'image/jpeg'},data:image});
      expect(r.ok(),await r.text()).toBe(true);complete=(await r.json()).complete;
      if(!complete)await delay(220);
    }
    expect(complete,'Generated face completes five pose fixture').toBe(true);
    const person=await api('POST','/api/enroll/'+draft.enrollment_id+'/finish',{});
    await page.reload();await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('[data-panel="observe"]')).toBeVisible();
    await expect(page.locator('.sidebar button[data-tab]')).toHaveCount(9);
    await expect(page.locator('[data-tab="overview"],[data-tab="maintenance"],[data-panel="overview"],[data-panel="maintenance"]')).toHaveCount(0);
    await expect(page.locator('.app-header .environment,.nav-caption,.sidebar-note,body>footer')).toHaveCount(0);
    expect(await page.locator('#admin-mobile-nav [data-destination]').evaluateAll(nodes=>nodes.map(n=>n.dataset.destination))).toEqual(['observe','people','events','menu']);

    // A curator can have several groups; browser chips and API scope must agree.
    await navigate('accounts');
    const accountForm=page.locator('#account-form');
    await accountForm.getByLabel('Имя пользователя',{exact:true}).fill('Куратор проверки');
    await accountForm.getByLabel('Логин пользователя',{exact:true}).fill('curator.layout');
    await accountForm.getByLabel('Пароль пользователя',{exact:true}).fill('test-layout-only-123');
    await accountForm.locator('#account-role').selectOption('teacher');
    const createGroups=accountForm.getByRole('group',{name:'Группы',exact:true});
    await createGroups.getByRole('button',{name:'ИС-21',exact:true}).click();
    await createGroups.getByRole('button',{name:'ИС-22',exact:true}).click();
    await expect(createGroups).toContainText('Выбрано: 2');
    await accountForm.getByRole('button',{name:'Создать кабинет',exact:true}).click();
    await expect(page.locator('#account-list')).toContainText('Куратор проверки');
    const curatorContext=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:375,height:812}});
    const curator=await curatorContext.newPage();curator.on('pageerror',e=>errors.push(e.message));
    await curator.goto(origin);await curator.getByLabel('Логин',{exact:true}).fill('curator.layout');
    await curator.getByLabel('Пароль',{exact:true}).fill('test-layout-only-123');
    await curator.getByRole('button',{name:'Войти',exact:true}).click();
    await expect(curator.locator('#recipient-workspace')).toBeVisible();
    let scope=await (await curator.request.get(origin+'/api/portal')).json();
    expect(scope.groups.map(g=>g.name).sort()).toEqual(['ИС-21','ИС-22']);
    expect((await curator.request.get(origin+'/api/cameras')).status()).toBe(403);
    const assignment=page.locator('#account-list').getByRole('group',{name:'Группы куратора Куратор проверки',exact:true});
    await assignment.getByRole('button',{name:'ИС-23',exact:true}).click();
    await expect(assignment).toContainText('Выбрано: 3');
    await page.locator('#account-list').getByRole('button',{name:'Сохранить группы',exact:true}).click();
    await expect(page.locator('#message')).toContainText('Группы сохранены');
    scope=await (await curator.request.get(origin+'/api/portal')).json();
    expect(scope.groups.map(g=>g.name).sort()).toEqual(['ИС-21','ИС-22','ИС-23']);
    await curatorContext.close();

    // Every admin destination fits both screen sizes and both color schemes.
    for(const width of [1366,1024,768,375]){
      await page.setViewportSize({width,height:width===375?812:900});
      for(const theme of ['dark','light']){
        if(await page.locator('html').getAttribute('data-theme')!==theme)await page.locator('#theme-toggle').click();
        await expect(page.locator('html')).toHaveAttribute('data-theme',theme);
        for(const tab of sections)await layout(tab,width,theme);
      }
    }
    await page.setViewportSize({width:375,height:812});
    await navigate('people');
    await expect(page.locator('#people-list')).toContainText('Тестов Александр Александрович');
    await page.locator('#people-search').fill('нет такого ученика');
    await expect(page.locator('#people-list')).toContainText('Ничего не найдено');
    await delay(2300);await expect(page.locator('#people-search')).toHaveValue('нет такого ученика');
    await page.locator('#people-search').fill('');

    // Polling must not tear down an open menu, history or partially edited form.
    const more=page.locator('#people-list').getByRole('button',{name:/Ещё|Другие действия/}).first();
    await more.click();
    await expect(page.locator('#people-list').getByRole('menuitem',{name:'Удалить',exact:true})).toBeVisible();
    await delay(2400);
    await expect(page.locator('#people-list').getByRole('menuitem',{name:'Удалить',exact:true})).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('#people-list').getByRole('menuitem',{name:'Удалить',exact:true})).toBeHidden();
    await page.locator('#people-list').getByRole('button',{name:'Редактировать',exact:true}).click();
    await expect(page.locator('dialog[open]')).toBeVisible();
    expect(await page.locator('dialog[open]').evaluate(e=>e.getBoundingClientRect().width)).toBeLessThanOrEqual(375);
    for(const width of [375,1366]){
      const height=width===375?812:900;
      await page.setViewportSize({width,height});
      const geometry=await page.locator('dialog[open]').evaluate(dialog=>{
        const box=dialog.getBoundingClientRect(),body=dialog.querySelector('.person-details-body');
        const footer=dialog.querySelector('.person-details-footer'),bodyBox=body.getBoundingClientRect(),footerBox=footer.getBoundingClientRect();
        return {width:innerWidth,top:box.top,bottom:box.bottom,left:box.left,right:box.right,
          columns:getComputedStyle(dialog.querySelector('.person-details-grid')).gridTemplateColumns.split(' ').length,
          bodyBottom:bodyBox.bottom,footerTop:footerBox.top,bodyScroll:body.scrollHeight,bodyHeight:body.clientHeight,
          buttons:[...footer.querySelectorAll('button')].map(b=>{const r=b.getBoundingClientRect();return {name:b.textContent,top:r.top,bottom:r.bottom,left:r.left,right:r.right};})};
      });
      expect(geometry.top).toBeGreaterThanOrEqual(0);expect(geometry.bottom).toBeLessThanOrEqual(height);
      expect(geometry.left).toBeGreaterThanOrEqual(0);expect(geometry.right).toBeLessThanOrEqual(width);
      expect(geometry.columns).toBe(width===375?1:2);
      expect(geometry.bodyBottom).toBeLessThanOrEqual(geometry.footerTop+1);
      for(const button of geometry.buttons){
        expect(button.top,button.name).toBeGreaterThanOrEqual(geometry.footerTop);
        expect(button.bottom,button.name).toBeLessThanOrEqual(height);
        expect(button.left,button.name).toBeGreaterThanOrEqual(0);expect(button.right,button.name).toBeLessThanOrEqual(width);
      }
      if(width===375){
        expect(geometry.bodyScroll).toBeGreaterThan(geometry.bodyHeight);
        await page.locator('dialog[open] .person-details-body').evaluate(e=>e.scrollTop=e.scrollHeight);
        await expect(page.locator('dialog[open]').getByRole('button',{name:'Сохранить анкету',exact:true})).toBeInViewport();
        await page.locator('dialog[open] .person-details-body').evaluate(e=>e.scrollTop=0);
      }
      dialogs.push(geometry);
      await page.screenshot({path:path.join(root,'reports/admin-grid-person-dialog-'+(width===375?'mobile':'desktop')+'-synthetic.png')});
    }
    await page.setViewportSize({width:375,height:812});
    await page.locator('dialog[open]').getByLabel('ФИО',{exact:true}).fill('Черновик, не сохранять');
    await delay(2300);await expect(page.locator('dialog[open]').getByLabel('ФИО',{exact:true})).toHaveValue('Черновик, не сохранять');
    await page.locator('dialog[open]').getByRole('button',{name:'Закрыть',exact:true}).click();
    await expect(page.locator('#people-list')).not.toContainText('Черновик, не сохранять');

    await navigate('cameras');
    const room=page.getByLabel('Кабинет камеры Камера лаборатории',{exact:true});
    const configure=page.getByRole('button',{name:'Настроить камеру Камера лаборатории',exact:true});
    await configure.click();
    await expect(room).toBeVisible();
    await room.fill('Несохранённый 204');
    await page.locator('#page-title').click();await delay(2400);
    await expect(room).toHaveValue('Несохранённый 204');
    await configure.click();

    // Mobile drawer closes with Escape and restores a usable page without overlays.
    await page.locator('#admin-menu-toggle').click();
    await expect(page.locator('body')).toHaveClass(/admin-menu-open/);
    await page.keyboard.press('Escape');
    await expect(page.locator('body')).not.toHaveClass(/admin-menu-open/);
    await navigate('people');
    await page.screenshot({path:path.join(root,'reports/admin-grid-people-mobile-synthetic.png'),fullPage:true});
    const targets=await page.locator('#people-register,#admin-menu-toggle,.person-actions>button').evaluateAll(nodes=>nodes.filter(e=>e.getBoundingClientRect().width).map(e=>({name:e.textContent.trim(),height:e.getBoundingClientRect().height})));
    for(const t of targets){if(t.height<43)throw new Error(`Touch target ${t.name||'menu'} is ${t.height}px high, expected 44px`);}

    await page.setViewportSize({width:1366,height:900});await navigate('people');
    await page.screenshot({path:path.join(root,'reports/admin-grid-people-desktop-synthetic.png'),fullPage:true});
    await page.locator('#people-list').getByRole('button',{name:/Ещё|Другие действия/}).first().click();
    await page.locator('#people-list').getByRole('menuitem',{name:'Удалить',exact:true}).click();
    await expect(page.locator('dialog[open]')).toContainText('Тестов Александр');
    await page.locator('dialog[open]').getByRole('button',{name:'Отмена',exact:true}).click();
    expect((await api('GET','/api/persons')).length,'Cancelling deletion keeps person').toBe(1);
    for(const width of [1366,375]){
      await page.setViewportSize({width,height:width===375?812:900});
      for(const tab of ['cameras','accounts']){
        await navigate(tab);
        await page.screenshot({path:path.join(root,'reports/admin-grid-'+tab+'-'+(width===375?'mobile':'desktop')+'-synthetic.png'),fullPage:true});
      }
    }
    await page.getByRole('button',{name:'Выйти',exact:true}).click();
    await expect(page.locator('#login-panel')).toBeVisible();
    expect((await page.request.get(origin+'/api/persons')).status()).toBe(401);
    expect(errors,'Browser runtime errors').toEqual([]);
    fs.writeFileSync(path.join(root,'reports/admin-grid-validation.json'),JSON.stringify({source:'isolated fake model, generated solid camera image; no production DB',checks:results,dialogs},null,2));
    console.log('Admin layout checks passed: 72 section/viewport/theme layouts; no overlapping header controls or clipped mobile labels; spaced account fields; curator multi-group chips and scoped API; mobile drawer and Escape; filters; polling preserves edits; dialogs; 44px touch targets; logout.');
  }catch(error){console.error(error.stack||error);console.error('Browser errors:',errors);console.error(serverLog.slice(-2500));if(page)await page.screenshot({path:path.join(root,'reports/admin-grid-failure-synthetic.png'),fullPage:true}).catch(()=>{});process.exitCode=1;}
  finally{await browser?.close();if(process.platform==='win32'){try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}else server.kill();}
})();
