// Browser-only i18n contract: mocked local origin, no server or production data.
const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..');
const html=`<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title data-i18n>QatysAI — посещаемость</title>
<link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/polish.css"><link rel="stylesheet" href="/admin-grid.css"><link rel="stylesheet" href="/group-picker.css"><link rel="stylesheet" href="/i18n.css"></head><body data-role="guest">
<header class="app-header"><button id="admin-menu-toggle" hidden aria-label="Меню">☰</button><a class="brand" href="/"><span class="brand-mark">◉</span><strong>QatysAI</strong></a><label class="language-control"><span class="sr-only">Язык</span><select id="language-select" aria-label="Язык"><option value="ru">Русский</option><option value="kk">Қазақша</option></select></label><button id="theme-toggle" data-i18n>Тёмная тема</button><button id="logout" data-i18n>Выйти</button></header>
<label id="name-label" data-i18n>Имя<input id="student-name" value="Люди"></label>
<input id="draft" value="Тестов Иван" placeholder="Поиск по имени" data-i18n-placeholder title="Добавить участника" data-i18n-title>
<input id="password" type="password" value="synthetic-secret-only">
<select id="group"><option value="people" selected>Люди</option><option value="groups">Группы</option></select>
<p id="student-data">Люди</p><button id="action" data-i18n="Очистить уведомления"><svg width="12" height="12"></svg>Очистить уведомления<span id="count">7</span></button>
<p id="explicit" data-i18n="Регистрация">Регистрация</p><div id="late"></div><p id="unsafe"></p>
<script type="module">import * as i18n from '/i18n.js';window.i18n=i18n;</script></body></html>`;

(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://i18n.qatysai.test/**',route=>{
   const url=new URL(route.request().url());
   const publicFiles=['/i18n.js','/locales/kk.js','/style.css','/polish.css','/admin-grid.css','/group-picker.css','/i18n.css'];
   const file=publicFiles.includes(url.pathname)?'web'+url.pathname:null;
   return route.fulfill({status:200,contentType:file?(file.endsWith('.css')?'text/css':'text/javascript'):'text/html',body:file?fs.readFileSync(path.join(root,file),'utf8'):html});
  });
  await page.goto('https://i18n.qatysai.test/');await page.waitForFunction(()=>Boolean(window.i18n));
  await expect(page.locator('html')).toHaveAttribute('lang','ru');
  await page.locator('#draft').fill('Не менять этот черновик');
  await page.evaluate(()=>{window.changes=[];window.stopLanguageListener=i18n.onLanguageChange(value=>changes.push(value));});
  await page.locator('#language-select').selectOption('kk');
  await expect(page.locator('html')).toHaveAttribute('lang','kk');
  await expect(page.locator('#name-label')).toContainText('Аты');
  await expect(page.locator('#draft')).toHaveAttribute('placeholder','Аты бойынша іздеу');
  await expect(page.locator('#draft')).toHaveAttribute('title','Қатысушы қосу');
  await expect(page.locator('#draft')).toHaveValue('Не менять этот черновик');
  await expect(page.locator('#student-name')).toHaveValue('Люди');
  await expect(page.locator('#group')).toHaveValue('people');
  await expect(page.locator('#group option').first()).toHaveText('Люди');
  await expect(page.locator('#student-data')).toHaveText('Люди');
  await expect(page.locator('#password')).toHaveValue('synthetic-secret-only');
  await expect(page.locator('#action')).toContainText('Хабарламаларды тазарту');
  expect(await page.locator('#action svg').count()).toBe(1);await expect(page.locator('#count')).toHaveText('7');
  expect(await page.evaluate(()=>i18n.t('Шаг {step} из {total}',{step:2,total:5}))).toBe('2 / 5-қадам');
  expect(await page.evaluate(()=>i18n.t('Выбрано: {count}',{count:3}))).toBe('Таңдалды: 3');
  expect(await page.evaluate(()=>i18n.t('Собрано 6 из 10 образцов'))).toBe('6 / 10 үлгі жиналды');
  expect(await page.evaluate(()=>i18n.locale())).toBe('kk-KZ');
  expect(await page.evaluate(()=>i18n.t('Неизвестное имя: {name}',{name:'Люди'}))).toBe('Неизвестное имя: Люди');
  expect(await page.evaluate(()=>i18n.t('Люди · Группы'))).toBe('Люди · Группы');
  await page.evaluate(()=>{
   const button=document.createElement('button');button.id='late-button';button.dataset.i18n='Сохранить';button.textContent='Сохранить';document.getElementById('late').append(button);
   const name=document.createElement('strong');name.id='late-name';name.textContent='Группы';document.getElementById('late').append(name);
   document.getElementById('unsafe').textContent=i18n.t('Здравствуйте, {name}',{name:'<img src=x onerror=alert(1)>'});
  });
  await expect(page.locator('#late-button')).toHaveText('Сақтау');
  await expect(page.locator('#late-name')).toHaveText('Группы');
  await expect(page.locator('#unsafe')).toHaveText('Сәлеметсіз бе, <img src=x onerror=alert(1)>');
  expect(await page.locator('#unsafe img').count()).toBe(0);
  await page.locator('#explicit').evaluate(el=>{el.dataset.i18n='Скан лица';el.textContent='Скан лица';});
  await expect(page.locator('#explicit')).toHaveText('Бетті сканерлеу');
  await page.locator('#draft').evaluate(el=>el.setAttribute('title','Скан лица'));
  await expect(page.locator('#draft')).toHaveAttribute('title','Бетті сканерлеу');
  await page.locator('#language-select').selectOption('ru');
  await expect(page.locator('#name-label')).toContainText('Имя');
  await expect(page.locator('#draft')).toHaveAttribute('placeholder','Поиск по имени');
  await expect(page.locator('#draft')).toHaveAttribute('title','Скан лица');
  await expect(page.locator('#action')).toContainText('Очистить уведомления');
  await expect(page.locator('#late-button')).toHaveText('Сохранить');
  expect(await page.evaluate(()=>changes)).toEqual(['kk','ru']);
  await page.locator('#language-select').selectOption('kk');await page.reload();
  await page.waitForFunction(()=>Boolean(window.i18n));
  await expect(page.locator('html')).toHaveAttribute('lang','kk');
  await expect(page.locator('#language-select')).toHaveValue('kk');
  expect(await page.title()).toBe('QatysAI — қатысу есебі');
  expect(await page.locator('#language-select option').allTextContents()).toEqual(['Русский','Қазақша']);
  expect(await page.locator('.language-globe').count()).toBe(1);
  expect(await page.locator('.language-chevron').count()).toBe(1);
  const styles=[];
  for(const role of ['guest','admin','teacher','parent']){
   for(const width of [375,1366]){
    await page.setViewportSize({width,height:width===375?812:900});
    for(const theme of ['dark','light']){
     await page.evaluate(({role,theme})=>{document.body.dataset.role=role;document.documentElement.dataset.theme=theme;document.querySelector('#admin-menu-toggle').hidden=role!=='admin';const toggle=document.querySelector('#theme-toggle');toggle.dataset.i18n=theme==='dark'?'Светлая тема':'Тёмная тема';toggle.textContent=i18n.t(toggle.dataset.i18n);},{role,theme});
     await page.waitForTimeout(180); // Let the deliberate 140 ms color transition settle.
     await page.locator('.brand').focus();await page.keyboard.press('Tab');
     await expect(page.locator('#language-select')).toBeFocused();
     const state=await page.locator('#language-select').evaluate(select=>{
      const s=getComputedStyle(select),box=select.getBoundingClientRect(),icon=document.querySelector('.language-globe').getBoundingClientRect();
      const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');ctx.font=s.font;
      return {background:s.backgroundColor,color:s.color,appearance:s.appearance,scheme:s.colorScheme,outline:parseFloat(s.outlineWidth),height:box.height,width:box.width,
       textWidth:ctx.measureText(select.selectedOptions[0].textContent).width,availableWidth:box.width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)-parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth),
       iconWidth:icon.width,iconHeight:icon.height,pageWidth:document.documentElement.scrollWidth,headerWidth:document.querySelector('.app-header').scrollWidth,headerHeight:document.querySelector('.app-header').getBoundingClientRect().height,viewport:innerWidth};
     });
     const luminance=color=>color.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
     const bg=luminance(state.background),fg=luminance(state.color),contrast=(Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05);
     if(contrast<4.5)throw new Error(`${role}/${theme}/${width} language contrast ${contrast}: ${JSON.stringify(state)}`);
     if(theme==='dark'){expect(bg).toBeLessThan(.15);expect(fg).toBeGreaterThan(.65);expect(state.scheme).toBe('dark');}
     expect(state.appearance).toBe('none');expect(state.height).toBeGreaterThanOrEqual(44);expect(state.outline).toBeGreaterThanOrEqual(2);
     expect(state.iconWidth).toBe(18);expect(state.iconHeight).toBe(18);expect(state.textWidth).toBeLessThanOrEqual(state.availableWidth);
     expect(state.pageWidth).toBeLessThanOrEqual(width+1);expect(state.headerWidth).toBeLessThanOrEqual(width+1);
     if(width===1366)expect(state.headerHeight).toBeLessThanOrEqual(80);
     styles.push({role,theme,viewportWidth:width,contrast:Number(contrast.toFixed(2)),...state});
     if(theme==='dark'){
      await page.evaluate(()=>document.activeElement.blur());
      await page.locator('.app-header').screenshot({path:path.join(root,'reports/language-control-'+role+'-dark-'+(width===375?'mobile':'desktop')+'-synthetic.png'),animations:'disabled'});
     }
    }
   }
  }
  fs.writeFileSync(path.join(root,'reports/language-control-styles.json'),JSON.stringify({source:'mocked local DOM with actual stylesheets; no app server, real user data or camera',checks:styles},null,2));
  expect(errors).toEqual([]);
  console.log('i18n passed: RU/KK switching and persistence; nested data preserved; safe attributes/templates/late nodes; keyboard-accessible modern language control, dark/light contrast and no overflow in all four roles at 375/1366. No real network or production data.');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
