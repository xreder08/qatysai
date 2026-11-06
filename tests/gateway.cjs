const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const path=require('node:path');const {WebSocket}=require('ws');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9555',id=randomUUID();
const delay=ms=>new Promise(r=>setTimeout(r,ms));let backend,relay,browser,log='';const sockets=[];
function start(exe,args,extra){const p=spawn(exe,args,{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:id,...extra},stdio:['ignore','pipe','pipe']});p.stdout.on('data',s=>log+=s);p.stderr.on('data',s=>log+=s);return p;}
function open(url,cookie){return new Promise((resolve,reject)=>{const s=new WebSocket(url,{rejectUnauthorized:false,headers:{Origin:origin,...(cookie?{Cookie:cookie}:{})}});sockets.push(s);s.once('open',()=>resolve(s));s.once('error',reject);});}
function message(s){return new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new Error('Message timeout')),5000);s.once('message',(data,binary)=>{clearTimeout(timer);resolve({data,binary});});});}
(async()=>{try{
 backend=start(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{PUBLIC_FRONTEND_ORIGIN:origin});
 relay=start(process.execPath,['tests/gateway_server.mjs'],{BACKEND_URL:'https://localhost:9443',PUBLIC_SITE_URL:origin,BACKEND_CA_FILE:path.join(root,'certs/local-ca.pem')});
 browser=await chromium.launch({channel:'msedge',headless:true});const context=await browser.newContext({ignoreHTTPSErrors:true}),p=await context.newPage();
 for(let i=0;i<80;i++){try{const r=await context.request.get('https://localhost:9443/_test/id');if(r.ok()&&(await r.json()).id===id)break;}catch{}await delay(200);}
 expect((await(await context.request.get('https://localhost:9443/_test/id')).json()).id).toBe(id);
 for(let i=0;i<50;i++){try{if((await context.request.get(origin+'/health')).ok())break;}catch{}await delay(100);}
 expect((await context.request.get(origin+'/api/persons')).status()).toBe(401);
 const recovered=await context.request.get(origin+'/api/_test/relay-error?mode=recover');expect(recovered.status()).toBe(200);expect((await recovered.json()).attempts).toBe(2);
 const failed=await context.request.get(origin+'/api/_test/relay-error?mode=always');expect(failed.status()).toBe(503);expect(failed.headers()['content-type']).toContain('application/json');expect((await failed.json()).upstream_status).toBe(530);expect(await failed.text()).not.toContain('<html>');
 const mutation=await context.request.post(origin+'/api/_test/relay-error?mode=mutation',{headers:{Origin:origin},data:{}});expect(mutation.status()).toBe(503);const counts=await(await context.request.get('https://localhost:9443/_test/relay-count')).json();expect(counts['GET:always']).toBe(2);expect(counts['POST:mutation']).toBe(1);
 expect((await context.request.post(origin+'/api/auth/login',{headers:{Origin:'https://evil.example'},data:{login:'admin',password:'test-password-only-123'}})).status()).toBe(403);
 const login=await context.request.post(origin+'/api/auth/login',{headers:{Origin:origin},data:{login:'admin',password:'test-password-only-123'}});expect(login.status()).toBe(200);
 const cookie=login.headers()['set-cookie'].split(';')[0];expect(login.headers()['set-cookie']).toContain('HttpOnly');expect(login.headers()['set-cookie']).toContain('Secure');
 expect((await(await context.request.get(origin+'/api/me')).json()).phone_base).toBe(origin);
 const cam=await(await context.request.post(origin+'/api/cameras',{headers:{Origin:origin},data:{name:'Synthetic relay camera'}})).json();
 const device=await(await context.request.post(origin+'/api/camera/activate',{headers:{Origin:origin},data:{code:cam.activation_path.split('/').at(-1)}})).json();
 await expect(open('wss://localhost:9555/ws/cameras/'+cam.id+'/preview')).rejects.toThrow();
 const phone=await open('wss://localhost:9555/ws/camera/preview');let next=message(phone);phone.send(JSON.stringify({device_token:device.device_token}));expect(JSON.parse((await next).data).type).toBe('ready');
 const viewer=await open('wss://localhost:9555/ws/cameras/'+cam.id+'/preview',cookie);
 const jpg=Buffer.from(await p.evaluate(()=>{const c=document.createElement('canvas');c.width=c.height=128;c.getContext('2d').fillRect(0,0,128,128);return c.toDataURL('image/jpeg').split(',')[1];}),'base64');
 const received=[];viewer.on('message',(data,binary)=>{if(binary)received.push(data);});next=message(phone);phone.send(jpg);expect(JSON.parse((await next).data).type).toBe('ack');
 for(let i=0;i<30&&!received.length;i++)await delay(100);expect(received[0]?.equals(jpg)).toBe(true);
 await context.request.post(origin+'/api/cameras/'+cam.id+'/revoke',{headers:{Origin:origin}});const closed=new Promise(resolve=>phone.once('close',resolve));phone.send(jpg);expect(await closed).toBe(1008);
 expect((await context.request.get(origin+'/api/gateway?__route=https://evil.example')).status()).toBe(404);
 await context.request.post(origin+'/api/auth/logout',{headers:{Origin:origin}});expect((await context.request.get(origin+'/api/persons')).status()).toBe(401);
 console.log('Relay passed: actual HTTP + WSS, same-origin cookie login/logout, CSRF denied, anonymous viewer denied, device activation, synthetic JPEG relay, revoke, no arbitrary upstream.');
}catch(e){console.error(e);console.error(log.slice(-2500));process.exitCode=1;}finally{for(const s of sockets)s.terminate();await browser?.close();for(const p of [relay,backend])if(p?.pid)try{execFileSync('taskkill',['/PID',String(p.pid),'/T','/F'],{stdio:'ignore'});}catch{}}})();
