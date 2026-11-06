// Isolated end-to-end test: synthetic camera, disposable DB, loopback TLS only.
const {chromium,expect}=require('@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const {randomUUID}=require('node:crypto');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),origin='https://localhost:9555',runId=randomUUID();
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let backend,relay,browser,phone,processLog='';
const pageErrors=[];
function start(executable,args,extra={}){
 const child=spawn(executable,args,{cwd:root,env:{...process.env,PYTHONUTF8:'1',TEST_RUN_ID:runId,...extra},stdio:['ignore','pipe','pipe']});
 child.stdout.on('data',data=>processLog+=data);child.stderr.on('data',data=>processLog+=data);
 return child;
}
function startRelay(upstream){return start(process.execPath,['tests/gateway_server.mjs'],{BACKEND_URL:upstream,PUBLIC_SITE_URL:origin,BACKEND_CA_FILE:path.join(root,'certs/local-ca.pem')});}
async function killOwned(child){
 if(!child?.pid||child.exitCode!==null)return;
 const exited=new Promise(resolve=>child.once('exit',resolve));
 try{execFileSync('taskkill',['/PID',String(child.pid),'/T','/F'],{stdio:'ignore'});}catch{if(child.exitCode===null)throw new Error('Could not stop owned test process');}
 await Promise.race([exited,delay(5000).then(()=>{if(child.exitCode===null)throw new Error('Owned test process did not exit');})]);
}
async function until(check,label,timeout=20000){
 const end=Date.now()+timeout;let last;
 while(Date.now()<end){try{const value=await check();if(value)return value;}catch(error){last=error;}await delay(150);}
 throw new Error(label+' timed out'+(last?' ('+last.name+')':''));
}
async function checked(response){expect(response.ok()).toBe(true);return response.json();}
(async()=>{try{
 backend=start(path.join(root,'.venv/Scripts/python.exe'),['tests/browser_server.py'],{PUBLIC_FRONTEND_ORIGIN:origin,PUBLIC_BACKEND_ORIGIN:''});
 relay=startRelay('https://localhost:9443');
 browser=await chromium.launch({channel:'msedge',headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
 const admin=await browser.newContext({ignoreHTTPSErrors:true});
 await until(async()=>{const response=await admin.request.get('https://localhost:9443/_test/id');return response.ok()&&(await response.json()).id===runId;},'Disposable backend identity');
 await until(async()=>{const response=await admin.request.get(origin+'/health');return response.ok();},'TLS relay');
 await checked(await admin.request.post(origin+'/api/auth/login',{headers:{Origin:origin},data:{login:'admin',password:'test-password-only-123'}}));
 const camera=await checked(await admin.request.post(origin+'/api/cameras',{headers:{Origin:origin},data:{name:'Synthetic stable phone'}}));
 const baseline=await checked(await admin.request.get(origin+'/api/cameras'));
 const observer=await admin.newPage();observer.on('pageerror',error=>pageErrors.push(error.message));
 await observer.goto(origin);
 await observer.evaluate(async cameraId=>{
  const image=document.createElement('img');image.id='test-preview';image.width=320;image.height=240;document.body.prepend(image);
  window.testPreview={frames:0,waiting:0};
  const {watchPreview}=await import('/static/capture.js');
  window.stopTestPreview=watchPreview(cameraId,url=>{image.src=url;window.testPreview.frames++;},()=>window.testPreview.waiting++,error=>window.testPreview.error=error.message);
 },camera.id);
 const phoneContext=await browser.newContext({ignoreHTTPSErrors:true,permissions:['camera'],viewport:{width:390,height:844}});
 // Edge's fake hardware can disappear on navigation. Keep reload deterministic
 // with a generated video track; JPEG encoding and network paths remain real.
 await phoneContext.addInitScript(()=>{
  navigator.mediaDevices.getUserMedia=async()=>{
   const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;
   const context=canvas.getContext('2d');let tick=0;
   function paint(){context.fillStyle='#607b99';context.fillRect(0,0,640,480);context.fillStyle='#fff';context.fillText('Synthetic stable camera '+tick++,20,30);requestAnimationFrame(paint);}
   paint();return canvas.captureStream(30);
  };
 });
 phone=await phoneContext.newPage();phone.on('pageerror',error=>pageErrors.push(error.message));
 let lostCredential,activations=0,firstRetry,frameInFlight=0,maxFrameInFlight=0,frameResponses=0;
 const frameRequests=new Set();
 phone.on('request',request=>{if(new URL(request.url()).pathname==='/api/camera/frame'){frameRequests.add(request);frameInFlight++;maxFrameInFlight=Math.max(maxFrameInFlight,frameInFlight);}});
 const finish=request=>{if(frameRequests.delete(request))frameInFlight--;};
 phone.on('requestfinished',finish);phone.on('requestfailed',finish);
 phone.on('response',response=>{if(new URL(response.url()).pathname==='/api/camera/frame'&&response.ok())frameResponses++;});
 await phone.route('**/api/camera/activate',async route=>{
  activations++;const body=route.request().postDataJSON();
  if(activations===1){firstRetry=body.retry_key;expect(typeof firstRetry).toBe('string');expect(firstRetry.length).toBeGreaterThanOrEqual(20);const response=await route.fetch();expect(response.status()).toBe(200);lostCredential=await response.json();await route.abort('failed');}
  else{expect(body.retry_key).toBe(firstRetry);await route.continue();}
 });
 await phone.goto(origin+camera.activation_path+'?start=1');
 await expect(phone).toHaveURL(origin+'/phone?camera='+camera.id+'&start=1',{timeout:20000});
 expect(activations).toBe(2);expect(lostCredential.camera_id).toBe(camera.id);
 const saved=await phone.evaluate(id=>JSON.parse(localStorage.getItem('qatysai-phone-devices-v1'))[id],camera.id);
 expect(saved).toEqual(lostCredential);
 expect((await phoneContext.request.get(origin+'/api/cameras')).status()).toBe(401);
 expect((await phoneContext.cookies()).some(cookie=>cookie.httpOnly)).toBe(false);
 await expect(phone.locator('#phone-status')).toHaveText('Передаю',{timeout:20000});
 await until(async()=>frameResponses>1,'Recognition frames');
 const result=await checked(await admin.request.get(origin+'/api/cameras/'+camera.id+'/result'));
 expect(result.waiting).not.toBe(true);expect(result.width).toBeGreaterThan(0);expect(result.faces.length).toBeGreaterThan(0);
 await until(async()=>observer.evaluate(()=>window.testPreview.frames>2),'Preview observer');
 await expect(observer.locator('#test-preview')).toBeVisible();
 expect(await observer.locator('#test-preview').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
 await phone.reload();
 await expect(phone.locator('#phone-status')).toHaveText('Передаю',{timeout:20000});
 expect(activations).toBe(2);
 expect(await phone.evaluate(id=>JSON.parse(localStorage.getItem('qatysai-phone-devices-v1'))[id],camera.id)).toEqual(saved);
 const previousResponses=frameResponses,previousPreview=await observer.evaluate(()=>window.testPreview.frames);
 await killOwned(relay);relay=null;
 // Leave the origin unavailable long enough to exercise reconnect/backoff.
 await delay(2500);
 expect(maxFrameInFlight).toBeLessThanOrEqual(1);
 relay=startRelay('https://127.0.0.1:9443');
 await until(async()=>(await admin.request.get(origin+'/health')).ok(),'Rotated upstream relay');
 await until(async()=>frameResponses>previousResponses+2,'Recognition after upstream rotation',25000);
 await until(async()=>observer.evaluate(previous=>window.testPreview.frames>previous+2,previousPreview),'Preview after upstream rotation',25000);
 await expect(phone.locator('#phone-status')).toHaveText('Передаю',{timeout:15000});
 await expect(observer.locator('#test-preview')).toBeVisible();
 expect(await observer.locator('#test-preview').evaluate(image=>image.complete&&image.naturalWidth>0)).toBe(true);
 expect(activations).toBe(2);expect(maxFrameInFlight).toBeLessThanOrEqual(1);
 const stats=await phone.evaluate(()=>window.aiCameraVideoStats);
 expect(stats.in_flight).toBeLessThanOrEqual(48);expect(stats.network_ms).toBeLessThan(3000);
 await expect(phone).toHaveURL(origin+'/phone?camera='+camera.id+'&start=1');
 const after=await checked(await admin.request.get(origin+'/api/cameras'));
 expect(after.map(item=>item.id)).toEqual(baseline.map(item=>item.id));
 expect(await phone.evaluate(id=>JSON.parse(localStorage.getItem('qatysai-phone-devices-v1'))[id],camera.id)).toEqual(saved);
 await checked(await admin.request.post(origin+'/api/cameras/'+camera.id+'/revoke',{headers:{Origin:origin}}));
 await expect(phone.locator('#phone-start')).toBeDisabled({timeout:15000});
 await until(async()=>phone.evaluate(()=>document.querySelector('#phone-video').srcObject===null),'Revoked camera stopped');
 expect(await phone.evaluate(id=>JSON.parse(localStorage.getItem('qatysai-phone-devices-v1'))[id]||null,camera.id)).toBe(null);
 expect((await phoneContext.request.post(origin+'/api/camera/preview',{headers:{Origin:origin,Authorization:'Bearer '+saved.device_token},data:Buffer.from('synthetic')})).status()).toBe(401);
 const stoppedAt=frameResponses;await delay(700);expect(frameResponses).toBe(stoppedAt);
 expect(pageErrors).toEqual([]);
 console.log('Stable phone passed: lost activation response recovered; anonymous synthetic phone; permanent URL and reload credential; recognition and visible preview resumed after owned relay restart/upstream rotation; one recognition request in flight; bounded preview; no extra cameras; revoked credential stopped.');
 }catch(error){console.error(error);if(phone&&!phone.isClosed())console.error('Phone diagnostics:',await phone.evaluate(()=>({status:document.querySelector('#phone-status')?.textContent,message:document.querySelector('#phone-message')?.textContent,visibility:document.visibilityState,media:!!document.querySelector('#phone-video')?.srcObject})).catch(()=>null));console.error(processLog.slice(-1800));process.exitCode=1;}
 finally{await browser?.close();await killOwned(relay);await killOwned(backend);}
})();
