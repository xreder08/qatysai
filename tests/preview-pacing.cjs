// Synthetic browser video + delayed ACKs. No real camera, backend or stored images.
const {chromium,expect}=require('@playwright/test');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..');
let browser;
const files={'/static/capture.js':'capture.js','/static/i18n.js':'i18n.js','/static/locales/kk.js':'locales/kk.js'};
const server=http.createServer((req,res)=>{if(req.url==='/'){res.writeHead(200,{'Content-Type':'text/html'});return res.end('<html><body></body></html>');}const file=files[req.url];if(!file){res.writeHead(404);return res.end();}res.writeHead(200,{'Content-Type':'text/javascript'});res.end(fs.readFileSync(path.join(root,'web',file)));});
(async()=>{try{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage();
 await page.goto('http://127.0.0.1:'+server.address().port);
 const results=await page.evaluate(async()=>{
  const {previewLoop,PREVIEW}=await import('/static/capture.js');const RealSocket=window.WebSocket;
  const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;canvas.getContext('2d').fillRect(0,0,640,480);const stream=canvas.captureStream(30),video=document.createElement('video');video.muted=true;video.srcObject=stream;await video.play();
  const results=[];
  try{for(const delay of [3,600]){
   let sent=0,peak=0,pending=0,stats,congested=false;
   class Socket{
    static OPEN=1;constructor(){this.readyState=1;this.closed=false;setTimeout(()=>this.onopen?.(),0);}
    get bufferedAmount(){return congested?70000:0;}
    send(data){if(typeof data==='string'){setTimeout(()=>this.onmessage?.({data:JSON.stringify({type:'ready'})}),0);return;}sent++;pending++;peak=Math.max(peak,pending);setTimeout(()=>{pending--;if(!this.closed)this.onmessage?.({data:JSON.stringify({type:'ack'})});},delay);}
    close(){this.closed=true;this.readyState=3;this.onclose?.({code:1000});}
   }
   window.WebSocket=Socket;const stop=previewLoop(video,{device_token:'synthetic'},error=>{throw error;},value=>stats=value);
   await new Promise(r=>setTimeout(r,2500));const beforeCongestion=sent;congested=true;await new Promise(r=>setTimeout(r,180));const duringCongestion=sent;congested=false;await new Promise(r=>setTimeout(r,180));const afterRecovery=sent;stop();const atStop=sent;await new Promise(r=>setTimeout(r,100));
   results.push({ack_ms:delay,send_fps:beforeCongestion/2.5,delivered_fps:stats?.fps,peak_in_flight:peak,max_in_flight:PREVIEW.maxInFlight,congestion_skipped:duringCongestion-beforeCongestion<=1,recovered:afterRecovery>duringCongestion,stopped:sent===atStop});
  }
  let created=0,closed=0,slowStats,peak=0,inFlight=0;
  class SlowSocket{static OPEN=1;constructor(){created++;this.readyState=1;this.closed=false;setTimeout(()=>this.onopen?.(),0);}get bufferedAmount(){return 0;}send(data){if(typeof data==='string'){setTimeout(()=>this.onmessage?.({data:JSON.stringify({type:'ready'})}),0);return;}inFlight++;peak=Math.max(peak,inFlight);setTimeout(()=>{inFlight--;if(!this.closed)this.onmessage?.({data:JSON.stringify({type:'ack'})});},4000);}close(){this.closed=true;closed++;this.readyState=3;this.onclose?.({code:1000});}}
  window.WebSocket=SlowSocket;const end=previewLoop(video,{device_token:'synthetic'},()=>{},stats=>slowStats=stats);await new Promise(r=>setTimeout(r,5200));results.push({slow_ack:true,created,closed_before_stop:closed,peak_in_flight:peak,max_in_flight:PREVIEW.maxInFlight,delivered_fps:slowStats?.fps});end();
  }finally{window.WebSocket=RealSocket;stream.getTracks().forEach(t=>t.stop());}
  return results;
 });
 for(const r of results){if(r.slow_ack){expect(r.created).toBe(1);expect(r.closed_before_stop).toBe(0);expect(r.peak_in_flight).toBeLessThanOrEqual(r.max_in_flight);expect(r.delivered_fps).toBeGreaterThan(20);continue;}expect(r.send_fps).toBeGreaterThan(24);expect(r.delivered_fps).toBeGreaterThan(24);expect(r.peak_in_flight).toBeLessThanOrEqual(r.max_in_flight);expect(r.congestion_skipped&&r.recovered&&r.stopped).toBe(true);}
 console.log('Preview pacing passed (synthetic):',JSON.stringify(results));
}catch(e){console.error(e);process.exitCode=1;}finally{await browser?.close();await new Promise(resolve=>server.close(resolve));}})();
