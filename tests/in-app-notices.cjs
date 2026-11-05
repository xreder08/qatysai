const fs=require('node:fs'),{chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:375,height:812}});
  await page.setContent('<html data-theme="dark"><body><aside id="notice" class="in-app-notice" role="status" hidden></aside></body></html>');
  await page.addStyleTag({content:fs.readFileSync('web/polish.css','utf8')});
  await page.evaluate(async source=>{
   const {createNoticeBanner}=await import('data:text/javascript;base64,'+btoa(unescape(encodeURIComponent(source))));
   window.center=createNoticeBanner(document.querySelector('#notice'),()=>window.opened=true);
   window.old={id:1,name:'Тестовый ученик',message:'Старое сообщение',observed_at:1};
   window.fresh={id:2,name:'Тестовый ученик',message:'ДЕМО: отсутствует на паре',observed_at:2};
   center.update([old]);
  },fs.readFileSync('web/in-app-notices.js','utf8').replace("'./notice-design.js'",JSON.stringify('data:text/javascript;base64,'+Buffer.from(fs.readFileSync('web/notice-design.js','utf8')).toString('base64'))));
  await expect(page.locator('#notice')).toBeHidden();
  await page.evaluate(()=>center.update([fresh,old]));
  await expect(page.locator('#notice')).toBeVisible();await expect(page.locator('#notice')).toContainText('ДЕМО: отсутствует');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.getByRole('button',{name:'Закрыть',exact:true}).click();
  await page.evaluate(()=>center.update([fresh,old]));await expect(page.locator('#notice')).toBeHidden();
  await page.evaluate(()=>center.update([{...fresh,id:3,read_at:1},{...fresh,id:4,resolved_at:1},fresh,old]));
  await expect(page.locator('#notice')).toBeHidden();
  await page.evaluate(()=>center.update([{...fresh,id:2,source:'admin'},fresh,old]));
  await page.getByRole('button',{name:'Открыть уведомления',exact:true}).click();
  expect(await page.evaluate(()=>window.opened)).toBe(true);expect(page.url()).toBe('about:blank');
  await page.evaluate(()=>center.reset());await expect(page.locator('#notice')).toBeHidden();
  console.log('In-app notices passed: mobile layout, no navigation, no duplicate/history popups, read/resolved suppression, separate IDs and logout reset.');
 }finally{await browser.close();}
})();
