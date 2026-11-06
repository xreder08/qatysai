// Browser recovery with intercepted network faults and an isolated test DB.
const {chromium,expect}=require('@playwright/test'),{spawn,execFileSync}=require('node:child_process'),{randomUUID}=require('node:crypto'),path=require('node:path');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9443',id=randomUUID(),pause=ms=>new Promise(r=>setTimeout(r,ms));let browser,server,log='';
(async()=>{try{
 server=spawn(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:id},stdio:['ignore','pipe','pipe']});server.stderr.on('data',s=>log+=s);server.stdout.on('data',s=>log+=s);
 browser=await chromium.launch({channel:'msedge',headless:true});const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1366,height:900}}),p=await ctx.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
 for(let i=0;i<80;i++){try{if((await(await ctx.request.get(origin+'/_test/id')).json()).id===id)break;}catch{}await pause(200);}expect((await(await ctx.request.get(origin+'/_test/id')).json()).id).toBe(id);
 await ctx.request.post(origin+'/api/auth/login',{headers:{Origin:origin},data:{login:'admin',password:'test-password-only-123'}});await ctx.request.post(origin+'/api/groups',{headers:{Origin:origin},data:{name:'Сохранённая группа'}});
 let firstMe=true,firstGroups=true,offline=false,unauthorized=false,slow=false,held=0,maxHeld=0;
 const fail=(route,status)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify({detail:'Synthetic connection failure'})});
 await p.route('**/api/me',route=>{if(firstMe){firstMe=false;return fail(route,503);}return route.continue();});
 await p.route('**/api/groups',async route=>{if(unauthorized)return fail(route,401);if(firstGroups||offline){firstGroups=false;return fail(route,503);}if(slow){held++;maxHeld=Math.max(held,maxHeld);await pause(3000);held--;}return route.continue();});
 await p.goto(origin);await expect(p.locator('#connection-status')).toBeVisible();await expect(p.locator('#workspace')).toBeVisible({timeout:15000});await expect(p.locator('#connection-status')).toBeHidden({timeout:15000});
 await p.locator('.sidebar [data-tab=register]').click();await p.locator('#registration-form [name=surname]').fill('Не терять введённое');offline=true;
 await expect(p.locator('#connection-status')).toBeVisible({timeout:10000});await expect(p.locator('#workspace')).toBeVisible();await expect(p.locator('#registration-form [name=surname]')).toHaveValue('Не терять введённое');
 for(const width of [375,1366]){await p.setViewportSize({width,height:900});await pause(200);expect(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);}
 offline=false;await expect(p.locator('#connection-status')).toBeHidden({timeout:15000});await expect(p.locator('#registration-form [name=surname]')).toHaveValue('Не терять введённое');
 slow=true;await expect.poll(()=>maxHeld,{timeout:6000}).toBe(1);await pause(5500);expect(maxHeld).toBe(1);slow=false;
 unauthorized=true;await expect(p.locator('#login-panel')).toBeVisible({timeout:15000});await expect(p.locator('#workspace')).toBeHidden();expect(errors).toEqual([]);
 await ctx.request.post(origin+'/api/auth/logout',{headers:{Origin:origin}});
 console.log('Connection recovery passed: session bootstrap outage, first data load outage, no sign-out/form loss on 503, automatic recovery, no overlapping slow polls, real 401 signs out. Synthetic faults only.');
}catch(e){console.error(e);console.error(log.slice(-2000));process.exitCode=1;}finally{await browser?.close();if(server?.pid)try{execFileSync('taskkill',['/PID',String(server.pid),'/T','/F'],{stdio:'ignore'});}catch{}}})();
