import {t} from './i18n.js';
import {api,openCamera,stopCamera,recognitionLoop,drawFaces,previewLoop} from './capture.js';
const $=s=>document.querySelector(s),parts=location.pathname.split('/').filter(Boolean),code=parts.length>1?parts.at(-1):'';
const registryKey='qatysai-phone-devices-v1',lastKey='qatysai-phone-last-device',legacyKey='ai-camera-device-'+code,retryKey='qatysai-phone-activation-'+code;
let device,stopPreview,stopLoop,facing='environment',wake,connected=false,lastResult,bootTimer,bootBusy=false,starting=false,startVersion=0,pageHidden=false,storageWarning='';
let wanted=new URLSearchParams(location.search).get('start')==='1',previewStats={fps:0,network_ms:0},recognitionFrames=[],lastAck=0,retryDelay=1000,recognitionError='',previewError='',lastErrorAt={preview:-Infinity,recognition:-Infinity};
function ui(id,value){const node=$(id),text=t(value);if(node.dataset.i18n!==value)node.dataset.i18n=value;if(node.textContent!==text)node.textContent=text;}
function status(message){ui('#phone-status',message);}
function previewHealthy(){return lastAck>0&&performance.now()-lastAck<6000;}
function transmissionMessage(){return (!previewHealthy()&&previewError)||recognitionError||storageWarning;}
function read(key){try{return JSON.parse(localStorage.getItem(key));}catch{return null;}}
function valid(value){return value&&Number.isInteger(value.camera_id)&&value.camera_id>0&&typeof value.device_token==='string'&&value.device_token.length>=20&&value.device_token.length<=200;}
function devices(){const values=read(registryKey);return values&&typeof values==='object'&&!Array.isArray(values)?values:{};}
function save(value){const values=devices();values[value.camera_id]=value;localStorage.setItem(registryKey,JSON.stringify(values));localStorage.setItem(lastKey,String(value.camera_id));if(code)localStorage.setItem(legacyKey,JSON.stringify(value));}
function canonical(){if(device){const query=new URLSearchParams({camera:String(device.camera_id)});if(wanted)query.set('start','1');history.replaceState(null,'','/phone?'+query);}}
function forget(){if(!device)return;const id=device.camera_id,values=devices();delete values[id];try{localStorage.setItem(registryKey,JSON.stringify(values));for(const key of Object.keys(localStorage)){if(key.startsWith('ai-camera-device-')&&read(key)?.camera_id===id)localStorage.removeItem(key);}if(localStorage.getItem(lastKey)===String(id))localStorage.removeItem(lastKey);}catch{}device=null;}
async function wakeUp(version=startVersion){try{if('wakeLock'in navigator&&document.visibilityState==='visible'){if(wake&&!wake.released)return;const lock=await navigator.wakeLock.request('screen');if(version!==startVersion||!connected||!wanted||pageHidden){await lock.release();return;}wake=lock;}}catch{}}
function stop(pause=false,keepCamera=false){startVersion++;if(!pause){wanted=false;clearTimeout(bootTimer);canonical();}connected=false;stopPreview?.();stopPreview=null;stopLoop?.();stopLoop=null;if(!keepCamera)stopCamera($('#phone-video'));$('#phone-boxes').replaceChildren();wake?.release().catch(()=>{});wake=null;lastAck=0;status('Отключено');$('#phone-start').disabled=!device;}
function transmissionError(error,source='preview'){if(error.status===401){stop();forget();$('#phone-start').disabled=true;ui('#phone-message','Доступ камеры отозван. В админке нажмите «Подключить телефон».');}else{const message=error.name==='AbortError'?'Сервер не ответил, повторяем подключение':error.message;if(source==='recognition')recognitionError=message;else previewError=message;const now=performance.now();if(now-lastErrorAt[source]<2000)return;lastErrorAt[source]=now;if(!previewHealthy())status('Переподключение');ui('#phone-message',transmissionMessage());}}
async function start(forceCamera=false){
 if(starting||!device||pageHidden)return;const video=$('#phone-video'),reuse=forceCamera!==true&&video.srcObject?.getVideoTracks().some(track=>track.readyState==='live');if(reuse&&connected){wanted=true;canonical();await video.play().catch(()=>{});await wakeUp();return;}starting=true;wanted=true;stop(true,reuse);canonical();$('#phone-start').disabled=true;const version=startVersion;let restartAfterCancel=false;
 try{
  // The page, saved credential, APIs and WSS all stay on one stable origin.
  // No request or redirect to a temporary tunnel domain before opening media.
  if(reuse)await video.play();else await openCamera(video,facing);if(version!==startVersion||!wanted){restartAfterCancel=true;stopCamera($('#phone-video'));return;}connected=true;await wakeUp(version);if(version!==startVersion||!wanted||pageHidden){restartAfterCancel=true;return;}status('Подключаю передачу…');recognitionError='';previewError='';lastErrorAt={preview:-Infinity,recognition:-Infinity};ui('#phone-message',storageWarning);previewStats={fps:0,network_ms:0};recognitionFrames=[];
  stopPreview=previewLoop($('#phone-video'),device,transmissionError,stats=>{lastAck=performance.now();previewStats=stats;window.aiCameraVideoStats=stats;previewError='';status('Передаю');ui('#phone-message',transmissionMessage());});
  stopLoop=recognitionLoop($('#phone-video'),device,result=>{if(recognitionError){recognitionError='';ui('#phone-message',transmissionMessage());}lastResult=result;const now=performance.now();recognitionFrames.push(now);recognitionFrames=recognitionFrames.filter(t=>now-t<5000);window.aiCameraRecognitionStats={fps:recognitionFrames.length>1?(recognitionFrames.length-1)*1000/(recognitionFrames.at(-1)-recognitionFrames[0]):0,total_ms:result.timing.total_ms};drawFaces($('#phone-boxes'),$('#phone-video'),result);$('#phone-timing').textContent=`Видео ${previewStats.fps.toFixed(1)} FPS · AI ${window.aiCameraRecognitionStats.fps.toFixed(1)} FPS · ${result.faces.length} лиц · ${result.width}×${result.height} · ${result.timing.total_ms} мс`;},error=>transmissionError(error,'recognition'));
 }catch(error){if(version===startVersion&&wanted){stop(true);ui('#phone-message',error.message);}else restartAfterCancel=true;}finally{starting=false;$('#phone-start').disabled=!device;if(restartAfterCancel&&wanted&&!pageHidden&&document.visibilityState==='visible'&&!connected)queueMicrotask(start);}
}
async function boot(){
 if(bootBusy)return;clearTimeout(bootTimer);bootBusy=true;
 try{
  const requested=new URLSearchParams(location.search).get('camera');
  device=code?read(legacyKey):devices()[requested||localStorage.getItem(lastKey)];if(!valid(device))device=null;
  if(!device){
   if(!code){status('Не подключено');ui('#phone-message','В этом браузере камера ещё не подключена. Откройте ссылку из админки: «Камеры» → «Подключить телефон».');return;}
   let retry=localStorage.getItem(retryKey);if(!retry){retry=crypto.randomUUID();localStorage.setItem(retryKey,retry);}
   const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),8000);try{device=await api('/api/camera/activate',{method:'POST',body:{code,retry_key:retry},signal:controller.signal});}finally{clearTimeout(timeout);}
  }
  try{save(device);storageWarning='';}catch{storageWarning='Браузер не сохраняет подключение. Откройте страницу в обычном режиме браузера.';}
  canonical();$('#phone-name').textContent=device.name;$('#phone-start').disabled=false;status('Готово к подключению');ui('#phone-message',storageWarning||'Нажмите «Включить камеру» и разрешите доступ.');retryDelay=1000;if(wanted)await start();
 }catch(error){status('Не подключено');ui('#phone-message',error.message);if(['SecurityError','QuotaExceededError'].includes(error.name)){ui('#phone-message','Браузер не сохраняет подключение. Откройте страницу в обычном режиме браузера.');return;}if(!error.status||(error.status>=200&&error.status<300)||error.status>=500){status('Переподключение');bootTimer=setTimeout(boot,retryDelay);retryDelay=Math.min(10000,retryDelay*2);}}
 finally{bootBusy=false;}
}
$('#phone-start').addEventListener('click',()=>start());
$('#phone-stop').addEventListener('click',()=>{stop();if(device)api('/api/camera/disconnect',{method:'POST',headers:{Authorization:'Bearer '+device.device_token}}).catch(()=>{});});
$('#phone-switch').addEventListener('click',async()=>{facing=facing==='environment'?'user':'environment';if(connected)await start(true);});
window.addEventListener('online',()=>{if(wanted&&!connected&&device)start();else if(!device)boot();});
document.addEventListener('visibilitychange',async()=>{if(document.visibilityState!=='visible'||!wanted)return;if(!device){boot();return;}const video=$('#phone-video');if(!connected||!video.srcObject?.getVideoTracks().some(track=>track.readyState==='live'))await start();else{await video.play().catch(()=>{});await wakeUp();}});
window.addEventListener('pagehide',()=>{pageHidden=true;stop(true);});window.addEventListener('pageshow',()=>{pageHidden=false;if(wanted&&!connected){if(device)start();else boot();}});window.addEventListener('resize',()=>drawFaces($('#phone-boxes'),$('#phone-video'),lastResult));
setInterval(()=>{if(connected&&!previewHealthy()){status('Переподключение');ui('#phone-message','Видео включено. Восстанавливаю передачу на сервер…');}},2000);
boot();
