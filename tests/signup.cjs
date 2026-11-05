// Self-registration integration on a disposable DB. No real users, camera or push.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',runId=randomUUID();
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const errors=[],publicRequests=[];
let browser,server,serverLog='',registerRequests=0;

async function language(page,locale){
  await page.locator('#language-select').selectOption(locale);
  await expect(page.locator('html')).toHaveAttribute('lang',locale);
}
async function fillSignup(page,{name,login,role='parent',password='signup-test-only-123',confirmation=password}){
  const form=page.locator('#signup-form');
  await form.locator('[name=name]').fill(name);await form.locator('[name=login]').fill(login);
  await form.locator('[name=role]').selectOption(role);
  await form.locator('[name=password]').fill(password);
  await form.locator('[name=password_confirmation]').fill(confirmation);
}
async function noOverflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);}
async function screenshots(page,prefix){
  for(const width of [375,1366]){
    await page.setViewportSize({width,height:width===375?812:900});await noOverflow(page);
    await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});await delay(100);
    await page.screenshot({path:path.join(root,'reports',prefix+'-'+(width===375?'mobile':'desktop')+'-synthetic.png'),fullPage:true});
  }
}

(async()=>{
  try{
    server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId},stdio:['ignore','pipe','pipe']});
    server.stdout.on('data',data=>serverLog+=data);server.stderr.on('data',data=>serverLog+=data);
    browser=await chromium.launch({channel:'msedge',headless:true});
    const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}});
    const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>{const url=new URL(request.url());if(url.pathname==='/api/auth/register')registerRequests++;if(url.pathname.startsWith('/api/')&&!page.url().includes('/phone/'))publicRequests.push(url.pathname);});
    for(let i=0;i<65;i++){try{const response=await page.request.get(origin+'/_test/id');if(response.ok()&&(await response.json()).id===runId)break;}catch{}await delay(200);}
    expect((await(await page.request.get(origin+'/_test/id')).json()).id,'Never test production or another server').toBe(runId);
    await page.goto(origin);await expect(page.locator('#login-view')).toBeVisible();
    expect((await page.request.get(origin+'/api/persons')).status()).toBe(401);
    await page.locator('#signup-open').click();await expect(page.locator('#signup-view')).toBeVisible();await expect(page.locator('#login-view')).toBeHidden();
    const form=page.locator('#signup-form');
    expect(await form.locator('[name=role] option').evaluateAll(options=>options.map(option=>option.value))).toEqual(['parent','teacher']);
    await fillSignup(page,{name:'Родитель регистрации',login:'signup.parent',confirmation:'different-test-only-123'});
    await language(page,'kk');
    await expect(form.locator('[name=name]')).toHaveValue('Родитель регистрации');
    await expect(form.locator('[name=login]')).toHaveValue('signup.parent');
    await expect(form.locator('[name=password]')).toHaveValue('signup-test-only-123');
    await expect(form.locator('[name=role]')).toHaveValue('parent');
    await form.locator('[type=submit]').click();
    await expect(page.locator('#signup-status')).toBeVisible();
    expect(registerRequests,'Password mismatch is rejected before creating an account').toBe(0);
    await language(page,'ru');await expect(page.locator('#signup-status')).toHaveText('Пароли не совпадают.');
    await expect(form.locator('[name=password_confirmation]')).toHaveAttribute('aria-invalid','true');
    await form.locator('[name=password_confirmation]').fill('signup-test-only-123');
    await page.locator('#signup-back').click();await expect(page.locator('#login-view')).toBeVisible();
    await page.locator('#signup-open').click();await expect(form.locator('[name=login]')).toHaveValue('signup.parent');
    await language(page,'kk');fs.mkdirSync(path.join(root,'reports'),{recursive:true});
    await screenshots(page,'signup-kk');
    const success=page.waitForResponse(response=>response.url()===origin+'/api/auth/register'&&response.request().method()==='POST');
    await form.locator('[type=submit]').click();expect((await success).status()).toBe(201);
    await expect(page.locator('#parent-workspace')).toBeVisible();await expect(page.locator('#workspace')).toBeHidden();await expect(page.locator('#recipient-workspace')).toBeHidden();
    let portal=await(await page.request.get(origin+'/api/portal')).json();expect(portal.people).toEqual([]);expect(portal.groups).toEqual([]);expect(portal.events).toEqual([]);
    await expect(page.locator('#parent-children')).not.toBeEmpty();
    for(const url of ['/api/persons','/api/cameras','/api/accounts','/api/groups'])expect((await page.request.get(origin+url)).status(),url).toBe(403);
    await expect(form.locator('[name=password]')).toHaveValue('');await expect(form.locator('[name=password_confirmation]')).toHaveValue('');
    await expect(page.locator('#message')).toHaveText('',{timeout:6500});await screenshots(page,'signup-parent-empty-kk');
    expect(publicRequests.some(url=>url==='/api/groups'||url==='/api/persons'||url==='/api/cameras'),'Public signup and the parent UI never fetch private directories').toBe(false);
    await page.locator('#logout').click();await language(page,'ru');
    await page.locator('#signup-open').click();
    await fillSignup(page,{name:'Повтор регистрации',login:'signup.parent'});
    const duplicate=page.waitForResponse(response=>response.url()===origin+'/api/auth/register');
    await form.locator('[type=submit]').click();expect((await duplicate).status()).toBe(409);
    await expect(page.locator('#signup-status')).toContainText('Этот логин уже занят');
    await expect(page.locator('#signup-view')).toBeVisible();expect((await page.request.get(origin+'/api/portal')).status()).toBe(401);

    // A successful creation followed by a temporary login failure must not invite re-registration.
    await fillSignup(page,{name:'Куратор регистрации',login:'signup.teacher',role:'teacher'});
    let interruptedLogin=false;
    await page.route('**/api/auth/login',route=>{if(!interruptedLogin){interruptedLogin=true;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Temporary synthetic sign-in interruption'})});}return route.continue();});
    const teacherCreated=page.waitForResponse(response=>response.url()===origin+'/api/auth/register');
    await form.locator('[type=submit]').click();expect((await teacherCreated).status()).toBe(201);
    await expect(page.locator('#login-view')).toBeVisible();await expect(page.locator('#signup-view')).toBeHidden();
    await expect(page.locator('#message')).toContainText('Аккаунт создан. Войдите');
    await expect(page.locator('#login-form [name=login]')).toHaveValue('signup.teacher');
    await expect(page.locator('#login-form [name=password]')).toHaveValue('');
    await expect(form.locator('[name=password]')).toHaveValue('');await expect(form.locator('[name=password_confirmation]')).toHaveValue('');
    await page.locator('#login-form [name=password]').fill('signup-test-only-123');await page.locator('#login-form button').click();
    await expect(page.locator('#recipient-workspace')).toBeVisible();await expect(page.locator('#parent-workspace')).toBeHidden();await expect(page.locator('#workspace')).toBeHidden();
    portal=await(await page.request.get(origin+'/api/portal')).json();expect(portal.people).toEqual([]);expect(portal.groups).toEqual([]);
    expect((await page.request.get(origin+'/api/cameras')).status()).toBe(403);
    await language(page,'kk');await noOverflow(page);await language(page,'ru');await expect(page.locator('#lesson-status')).toContainText('Администратор пока не назначил');
    await page.locator('#logout').click();await expect(page.locator('#login-view')).toBeVisible();
    await page.locator('#login-form [name=login]').fill('admin');await page.locator('#login-form [name=password]').fill('test-password-only-123');await page.locator('#login-form button').click();
    await expect(page.locator('#workspace')).toBeVisible();await page.locator('.sidebar [data-tab=accounts]').click();
    await expect(page.locator('#account-list')).toContainText('Родитель регистрации');await expect(page.locator('#account-list')).toContainText('Куратор регистрации');
    await expect(page.locator('#account-list .account-assignment-empty')).toHaveCount(2);
    const accounts=await(await page.request.get(origin+'/api/accounts')).json();expect(accounts.length).toBe(2);expect(accounts.every(account=>account.people.length===0&&account.groups.length===0)).toBe(true);
    expect(registerRequests).toBe(3);expect(errors).toEqual([]);
    fs.writeFileSync(path.join(root,'reports/signup-validation.json'),JSON.stringify({source:'Disposable test database; no real accounts',roles:['parent','teacher'],languages:['ru','kk'],viewports:[375,1366],passwordMismatchBeforeRequest:true,duplicateRejected:true,ordinaryLoginAfterRegister:true,partialSuccessLoginRecovery:true,newAccountsHaveNoAssignments:true,privateDirectoriesDenied:true,pageErrors:errors},null,2));
    console.log('Signup passed: public UI for parent/curator, KK/RU drafts, mismatch before POST, duplicate409, 201 creation+login, partial login recovery, no assignments/private access, 375/1366. Disposable users only.');
  }catch(error){console.error(error);console.error('Page errors:',errors);console.error(serverLog.slice(-3500));process.exitCode=1;}
  finally{await browser?.close();if(server){if(process.platform==='win32'){try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}else server.kill();}}
})();
