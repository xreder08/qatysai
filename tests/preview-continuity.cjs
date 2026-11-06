// Real browser JPEG decoding with a synthetic socket; no camera/backend/data.
const {chromium,expect}=require('@playwright/test');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..');
let browser;
const files={'/static/capture.js':'capture.js','/static/i18n.js':'i18n.js','/static/locales/kk.js':'locales/kk.js'};
const server=http.createServer((request,response)=>{
 if(request.url==='/'){response.writeHead(200,{'Content-Type':'text/html'});return response.end('<!doctype html><html><body></body></html>');}
 const file=files[request.url];if(!file){response.writeHead(404);return response.end();}
 response.writeHead(200,{'Content-Type':'text/javascript'});response.end(fs.readFileSync(path.join(root,'web',file)));
});
(async()=>{try{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('http://127.0.0.1:'+server.address().port);
 const result=await page.evaluate(async()=>{
  const native={WebSocket:window.WebSocket,setTimeout:window.setTimeout.bind(window),clearTimeout:window.clearTimeout.bind(window),setInterval:window.setInterval.bind(window),clearInterval:window.clearInterval.bind(window),create:URL.createObjectURL,revoke:URL.revokeObjectURL};
  const sleep=milliseconds=>new Promise(resolve=>native.setTimeout(resolve,milliseconds));
  const timers=new Set(),intervals=new Set(),urls=new Set(),sockets=[];
  window.setTimeout=(callback,milliseconds,...args)=>{let id;id=native.setTimeout(()=>{timers.delete(id);callback(...args);},milliseconds);timers.add(id);return id;};
  window.clearTimeout=id=>{timers.delete(id);native.clearTimeout(id);};
  window.setInterval=(callback,milliseconds,...args)=>{const id=native.setInterval(callback,milliseconds,...args);intervals.add(id);return id;};
  window.clearInterval=id=>{intervals.delete(id);native.clearInterval(id);};
  URL.createObjectURL=blob=>{const url=native.create.call(URL,blob);urls.add(url);return url;};
  URL.revokeObjectURL=url=>{urls.delete(url);native.revoke.call(URL,url);};
  class Socket{
   static OPEN=1;
   constructor(url){this.url=url;this.readyState=1;sockets.push(this);}
   message(data){if(this.readyState===1)this.onmessage?.({data:typeof data==='string'||data instanceof Blob?data:JSON.stringify(data)});}
   close(code=1000){if(this.readyState===3)return;this.readyState=3;this.onclose?.({code});}
  }
  window.WebSocket=Socket;
  const output={},stops=[];
  function check(condition,label){if(!condition)throw new Error(label);}
  async function until(check,label,timeout=2000){const deadline=performance.now()+timeout;while(performance.now()<deadline){if(check())return;await sleep(20);}throw new Error(label+' timed out');}
  try{
   const {watchPreview}=await import('/static/capture.js');
   const canvas=document.createElement('canvas');canvas.width=128;canvas.height=96;canvas.getContext('2d').fillRect(0,0,128,96);
   const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg'));
   const image=document.createElement('img');image.id='preview';document.body.append(image);
   const frames=[],waiting=[],failures=[];
   const stop=watchPreview(1,(url,metadata,stats)=>{image.src=url;frames.push({url,metadata,stats,at:performance.now()});},state=>{
    waiting.push({...state,at:performance.now()});if(!state.reconnecting)image.removeAttribute('src');
   },error=>failures.push({status:error.status,message:error.message}));stops.push(stop);
   const deliver=(socket,sequence)=>{socket.message({type:'frame',sequence,age_ms:12,faces:[{name:'Synthetic face'}]});socket.message(jpeg);};
   const first=sockets[0];
   for(let sequence=1;sequence<=3;sequence++){deliver(first,sequence);await until(()=>frames.length===sequence,'Initial JPEG paint');await sleep(70);}
   await image.decode();check(image.naturalWidth===128,'Synthetic JPEG decoded');
   const initialWaiting=waiting.length,heldUrl=image.src;
   first.message({type:'waiting'});await sleep(1000);
   check(waiting.length===initialWaiting,'One second waiting does not reset display');check(image.src===heldUrl&&image.naturalWidth===128,'Short gap preserves image');
   deliver(first,4);await until(()=>frames.length===4,'Short-gap recovery');
   check(frames.at(-1).stats.fps>0,'Short gap preserves real FPS history');
   output.short_gap={fps:frames.at(-1).stats.fps,kept_image:true,waiting_callbacks:waiting.length-initialWaiting};
   const preNotice=waiting.length,noticeUrl=image.src;
   first.message({type:'waiting'});
   await until(()=>waiting.slice(preNotice).some(state=>state.reconnecting),'Reconnection grace notice',2600);
   const notice=waiting.slice(preNotice).find(state=>state.reconnecting);
   check(notice.has_frame===true&&notice.stale_ms>=1500,'Grace notice reports stale retained frame');
   check(image.src===noticeUrl&&image.naturalWidth===128,'Reconnection notice preserves decoded image');
   deliver(first,5);await until(()=>frames.length===5,'Recovery on same subscription');
   check(sockets.length===1&&frames.at(-1).metadata.sequence===5,'Recovery uses existing subscriber and fresh metadata');
   output.reconnecting={stale_ms:notice.stale_ms,kept_image:true,recovered:true};
   first.close(1006);const beforeCloseNotice=waiting.length;
   await sleep(300);check(waiting.length===beforeCloseNotice,'Transport close does not immediately reset display');
   await until(()=>sockets.length===2,'Transient transport reconnect');
   const reconnected=sockets.at(-1);deliver(reconnected,6);await until(()=>frames.length===6,'New socket JPEG recovery');
   check(failures.length===0,'Transient close does not report permanent error');
   // Repeated server waiting messages must not postpone stale/offline forever.
   const sustainedStart=waiting.length,offlineStarted=performance.now();
   reconnected.message({type:'waiting'});
   const repeat=native.setInterval(()=>reconnected.message({type:'waiting'}),1000);
   try{await until(()=>waiting.slice(sustainedStart).some(state=>state.reconnecting===false&&state.has_frame===true),'Sustained outage placeholder',9500);}finally{native.clearInterval(repeat);}
   const offline=waiting.slice(sustainedStart).find(state=>state.reconnecting===false&&state.has_frame===true);
   check(offline.stale_ms>=8000,'Offline waits eight seconds');check(!image.hasAttribute('src'),'Sustained offline replaces image');
   output.offline={stale_ms:offline.stale_ms,elapsed_ms:performance.now()-offlineStarted};
   deliver(reconnected,7);await until(()=>frames.length===7,'Recovery after offline');
   check(frames.at(-1).stats.fps===0,'Long outage does not invent live FPS');
   const beforeUnauthorized=waiting.length,unauthorizedAt=performance.now(),socketCount=sockets.length;
   reconnected.close(1008);
   check(waiting.length===beforeUnauthorized+1,'Unauthorized notifies immediately');
   const denied=waiting.at(-1);check(denied.unauthorized===true&&denied.reconnecting===false&&denied.has_frame===false,'Unauthorized clears retained frame');
   check(failures.at(-1)?.status===401,'Unauthorized reports permanent 401');check(urls.size===0,'Unauthorized revokes retained object URL immediately');
   await sleep(1250);check(sockets.length===socketCount,'Unauthorized does not reconnect');
   output.unauthorized={immediate_ms:denied.at-unauthorizedAt,retries:0};
   stop();
   // Stopping during an in-progress decode must also discard its object URL.
   let lateFrames=0,lateWaiting=0;
   const stopPending=watchPreview(2,()=>lateFrames++,()=>lateWaiting++,()=>{throw new Error('Unexpected cleanup error');});stops.push(stopPending);
   deliver(sockets.at(-1),1);stopPending();const waitingAtStop=lateWaiting;
   await sleep(1700);
   check(lateFrames===0&&lateWaiting===waitingAtStop,'Stopped subscriber emits no delayed callbacks');
   check(urls.size===0,'Cleanup revokes every object URL');check(timers.size===0&&intervals.size===0,'Cleanup cancels timers and reconnects');
   check(sockets.every(socket=>socket.readyState===3),'Cleanup closes every socket');
   output.cleanup={object_urls:urls.size,timeouts:timers.size,intervals:intervals.size,late_frames:lateFrames};
   return output;
  }finally{
   for(const stop of stops)stop();for(const id of timers)native.clearTimeout(id);for(const id of intervals)native.clearInterval(id);for(const url of urls)native.revoke.call(URL,url);
   window.WebSocket=native.WebSocket;window.setTimeout=native.setTimeout;window.clearTimeout=native.clearTimeout;window.setInterval=native.setInterval;window.clearInterval=native.clearInterval;URL.createObjectURL=native.create;URL.revokeObjectURL=native.revoke;
  }
 });
 expect(errors).toEqual([]);expect(result.cleanup.object_urls).toBe(0);
 console.log('Preview continuity passed (synthetic JPEG):',JSON.stringify(result));
 }catch(error){console.error(error);process.exitCode=1;}finally{await browser?.close();await new Promise(resolve=>server.close(resolve));}
})();
