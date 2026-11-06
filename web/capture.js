import {t} from './i18n.js';
// Request Full HD, preserving source detail for recognition. SCRFD still uses
// DET_SIZE, while alignment/embedding sample the original frame in server RAM.
// Preview has its own 640px stream; these dimensions are ideals, not guarantees.
export const CAPTURE={width:1920,height:1080,fps:30,sendWidth:1920,jpegQuality:.85,intervalMs:250};
export async function api(path,options={}){
 const headers={...options.headers};let body=options.body;if(body&&!(body instanceof Blob)){headers['Content-Type']='application/json';body=JSON.stringify(body);}
 let response;try{response=await fetch(path,{credentials:'include',...options,body,headers});}catch(error){if(error.name==='AbortError')throw error;throw new Error(t('Не удалось связаться с сервером. Проверьте интернет и повторите действие.'));}
 if(response.status===204)return null;
 let data;try{data=await response.json();}catch{
  const status=response.status;
  const label=status===401?'Сессия истекла. Войдите снова.':status===413?'Кадр слишком большой. Уменьшите разрешение и повторите.':status===429?'Слишком много запросов. Подождите немного и повторите.':status>=500?'Связь с сервером на ноутбуке временно прервалась. Подождите несколько секунд и повторите действие.':'Не удалось получить данные. Обновите страницу и повторите действие.';
  const error=new Error(t(label)+' (HTTP '+status+')');error.status=status;throw error;
 }
 if(!response.ok){const e=new Error(typeof data.detail==='string'?data.detail:Array.isArray(data.detail)?data.detail.map(d=>({student_phone:'Телефон студента',parent_phone:'Телефон родителя',home_address:'Домашний адрес',tax_id:'ИИН / ИНН'}[d.loc?.at(-1)]||'Поле')+': '+d.msg.replace(/^Value error, /,'')).join('; '):'Проверьте введённые данные');e.status=response.status;throw e;}return data;
}
export async function openCamera(video,facing='user',deviceId=''){
 if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia)throw new Error('Для камеры нужен доверенный HTTPS. Установите локальный сертификат по README.');
 stopCamera(video);
 const constraints={audio:false,video:{facingMode:{ideal:facing},width:{ideal:CAPTURE.width},height:{ideal:CAPTURE.height},frameRate:{ideal:CAPTURE.fps,max:30}}};
 if(deviceId){delete constraints.video.facingMode;constraints.video.deviceId={exact:deviceId};}
 let stream;
 try{stream=await navigator.mediaDevices.getUserMedia(constraints);}catch(error){
  if(['NotReadableError','AbortError','OverconstrainedError'].includes(error.name)||(!deviceId&&error.name==='NotFoundError')){
   // Give the previously stopped camera time to release its Windows driver.
   // Retry once with its native mode; keep the selected device, never probe others.
   await new Promise(resolve=>setTimeout(resolve,350));
   try{stream=await navigator.mediaDevices.getUserMedia({audio:false,video:deviceId?{deviceId:{exact:deviceId}}:true});}
   catch(retryError){throw cameraStartError(retryError);}
  }else throw cameraStartError(error);
 }
 try{video.srcObject=stream;await video.play();return stream;}
 catch(error){stream.getTracks().forEach(track=>track.stop());video.srcObject=null;throw cameraStartError(error);}
}
function cameraStartError(error){
 const messages={NotReadableError:'Не удалось запустить камеру. Она может быть занята другой вкладкой или программой. Закройте их и повторите скан.',AbortError:'Камера не смогла запуститься. Повторите попытку; для USB-камеры проверьте подключение.',NotAllowedError:'Доступ к камере запрещён. Разрешите камеру для этого сайта в настройках браузера.',NotFoundError:'Камера не найдена. Проверьте подключение и выберите доступную камеру в разделе «Наблюдение».',OverconstrainedError:'Выбранная камера не поддерживает запрошенный режим.',SecurityError:'Браузер запретил доступ к камере. Проверьте разрешение сайта и доверие HTTPS-сертификату.'};
 const result=new Error(messages[error.name]||'Не удалось открыть видео камеры. Проверьте её подключение и разрешение браузера.');result.name='CameraStartError';result.cameraCode=error.name;return result;
}
export function stopCamera(video){video.srcObject?.getTracks().forEach(t=>t.stop());video.srcObject=null;}
const captureCanvases=new WeakMap();
export async function jpeg(video,width=CAPTURE.sendWidth,quality=CAPTURE.jpegQuality,maxHeight=Infinity){
 if(!video.videoWidth)throw new Error('Камера ещё не готова');
 const scale=Math.min(1,width/video.videoWidth,maxHeight/video.videoHeight);let canvases=captureCanvases.get(video);if(!canvases){canvases=new Map();captureCanvases.set(video,canvases);}let canvas=canvases.get(width);if(!canvas){canvas=document.createElement('canvas');canvases.set(width,canvas);}const w=Math.max(1,Math.round(video.videoWidth*scale)),h=Math.max(1,Math.round(video.videoHeight*scale));if(canvas.width!==w)canvas.width=w;if(canvas.height!==h)canvas.height=h;
 // videoWidth/videoHeight already describe the upright browser-decoded frame.
 // Never apply screen.orientation rotation a second time. CSS mirroring is preview-only.
 canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
 return new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('Не удалось получить кадр')),'image/jpeg',quality));
}
const colors={recognized:'#22c55e',confirming:'#facc15',uncertain:'#fb923c',unknown:'#a0aec0'};
export function drawFaces(svg,video,result){
 svg.replaceChildren();if(!result?.faces||!(video.videoWidth||video.naturalWidth))return;
 const w=video.clientWidth,h=video.clientHeight,scale=Math.min(w/result.width,h/result.height),iw=result.width*scale,ih=result.height*scale,ox=(w-iw)/2,oy=(h-ih)/2;
 svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
 for(const face of result.faces){const [a,b,c,d]=face.bbox,x=ox+a*iw,y=oy+b*ih;const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');Object.entries({x,y,width:(c-a)*iw,height:(d-b)*ih,rx:6,fill:'none',stroke:face.other_group?'#fb923c':(colors[face.status]||colors.unknown),'stroke-width':2}).forEach(([k,v])=>rect.setAttribute(k,v));
 const text=document.createElementNS(rect.namespaceURI,'text'),groupLabel=t(face.group_hint||(face.group_name?'Группа: '+face.group_name:''));
 const labelX=Math.max(4,x);text.setAttribute('x',labelX);text.setAttribute('y',Math.max(groupLabel?34:16,y-(groupLabel?24:6)));text.setAttribute('fill',face.other_group?'#fb923c':(colors[face.status]||colors.unknown));text.setAttribute('font-size','15');
 const name=document.createElementNS(rect.namespaceURI,'tspan');name.textContent=face.name||t({confirming:'Подтверждаю',uncertain:'Не уверен',unknown:'Не зарегистрирован'}[face.status]);text.append(name);
 if(groupLabel){const group=document.createElementNS(rect.namespaceURI,'tspan');group.setAttribute('x',labelX);group.setAttribute('dy','16');group.setAttribute('font-size','13');group.textContent=groupLabel;text.append(group);}svg.append(rect,text);}

}
export function recognitionLoop(video,device,onResult,onError){
 let stopped=false,timer,controller;const loop=async()=>{if(stopped)return;const started=performance.now();try{const blob=await jpeg(video);if(stopped)return;controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),12000);let result;try{result=await api('/api/camera/frame',{method:'POST',body:blob,headers:{Authorization:'Bearer '+device.device_token},signal:controller.signal});}finally{clearTimeout(timeout);}if(!stopped)onResult({...result,network_ms:Math.round(performance.now()-started)});}catch(e){if(!stopped&&e.status!==409){onError(e);if(e.status===401){stopped=true;return;}}}finally{if(!stopped)timer=setTimeout(loop,Math.max(0,CAPTURE.intervalMs-(performance.now()-started)));}};
 loop();return()=>{stopped=true;clearTimeout(timer);controller?.abort();};
}

export const PREVIEW={width:640,quality:.6,fps:30,maxBufferedBytes:65536,maxInFlight:48};
export function socketUrl(path){return 'wss://'+location.host+path;}
export function previewLoop(video,device,onError,onStats){
 let stopped=false,timer,socket,lastSend=0,encoding=false,ready=false,reconnect,watchdog,handshake,lastProgress=0;
 let frames=[],rtts=[],pending=[];
 function later(){if(!stopped)timer=setTimeout(send,Math.max(0,1000/PREVIEW.fps-(performance.now()-lastSend)));}
 async function send(){
  if(stopped||!ready||encoding)return;
  // ACKs measure delivery, not the sending clock. Stop-and-wait caps FPS at
  // 1 / network RTT (often 1–2 FPS through a distant relay). Keep only bounded
  // timestamps in flight, never a queue of encoded images. Skip congested ticks.
  if(socket.bufferedAmount>PREVIEW.maxBufferedBytes||pending.length>=PREVIEW.maxInFlight){lastSend=performance.now();later();return;}
  encoding=true;lastSend=performance.now();
  // Count JPEG encoding in the frame budget; adding a full interval after it
  // unnecessarily capped the stream below the camera frame rate.
  const connection=socket;
  try{const blob=await jpeg(video,PREVIEW.width,PREVIEW.quality,PREVIEW.width);if(stopped||socket!==connection||!ready||connection.readyState!==WebSocket.OPEN)return;if(connection.bufferedAmount<=PREVIEW.maxBufferedBytes){socket.send(blob);pending.push(performance.now());}}
  catch(e){if(!stopped)onError?.(e);}finally{encoding=false;if(socket===connection&&ready)later();}
 }
 function connect(){
  if(stopped)return;ready=false;pending=[];socket=new WebSocket(socketUrl('/ws/camera/preview'));handshake=setTimeout(()=>{if(!stopped&&!ready)socket.close();},15000);
  socket.onopen=()=>socket.send(JSON.stringify({device_token:device.device_token}));
  socket.onmessage=e=>{const message=JSON.parse(e.data);if(message.type==='ready'){clearTimeout(handshake);lastProgress=performance.now();ready=true;send();}else if(message.type==='ack'){
   const now=performance.now(),sent=pending.shift();if(sent===undefined)return;lastProgress=now;frames.push(now);frames=frames.filter(t=>now-t<2000);rtts.push(now-sent);if(rtts.length>30)rtts.shift();
   onStats?.({fps:frames.length>1?(frames.length-1)*1000/(frames.at(-1)-frames[0]):0,network_ms:rtts.reduce((a,b)=>a+b,0)/rtts.length,in_flight:pending.length});
  }};
  socket.onclose=e=>{ready=false;pending=[];frames=[];clearTimeout(timer);clearTimeout(handshake);if(stopped)return;if(e.code===1008){const error=new Error('Доступ камеры отозван');error.status=401;onError?.(error);return;}if(e.code===1007){const error=new Error('Некорректный кадр предпросмотра. Обновите страницу камеры.');error.status=422;onError?.(error);return;}reconnect=setTimeout(connect,1000);};
  socket.onerror=()=>{};
 }
 // Slow but progressing ACKs are not a dead connection. Closing on the oldest
 // pending timestamp caused repeated reconnects on mobile networks.
 watchdog=setInterval(()=>{if(ready&&pending.length&&performance.now()-lastProgress>8000)socket?.close();},1000);
 connect();return()=>{stopped=true;clearTimeout(timer);clearTimeout(reconnect);clearTimeout(handshake);clearInterval(watchdog);socket?.close();};
}

export function watchPreview(cameraId,onFrame,onWaiting,onError){
 let stopped=false,unauthorized=false,socket,reconnect,decoding=false,pending=null,metadata={},currentUrl=null,frames=[],lastPaint=0,phase='';
 function waiting(){
  if(stopped||unauthorized)return;
  const age=lastPaint?performance.now()-lastPaint:0;
  if(lastPaint&&age<1500)return;
  const next=lastPaint&&age<8000?'reconnecting':'offline';
  if(next===phase)return;phase=next;
  if(next==='offline')frames=[];
  onWaiting({reconnecting:next==='reconnecting',has_frame:!!lastPaint,stale_ms:Math.round(age)});
 }
 const freshness=setInterval(waiting,250);
 async function paint(){
  if(decoding||!pending||stopped||unauthorized)return;decoding=true;const item=pending;pending=null;
  const url=URL.createObjectURL(item.blob);
  try{const probe=new Image();probe.src=url;await probe.decode();if(stopped||unauthorized){URL.revokeObjectURL(url);return;}
   const now=performance.now();frames.push(now);frames=frames.filter(t=>now-t<2000);
   lastPaint=now;phase='live';
   const fps=frames.length>1?(frames.length-1)*1000/(frames.at(-1)-frames[0]):0;
   const previous=currentUrl;currentUrl=url;onFrame(url,item.metadata,{fps,relay_ms:item.metadata.age_ms||0});if(previous)URL.revokeObjectURL(previous);
  }catch{URL.revokeObjectURL(url);}finally{decoding=false;if(pending&&!stopped)paint();}
 }
 function connect(){
  if(stopped)return;socket=new WebSocket(socketUrl('/ws/cameras/'+cameraId+'/preview'));
  socket.onmessage=e=>{if(typeof e.data==='string'){const data=JSON.parse(e.data);if(data.type==='frame')metadata=data;else if(data.type==='waiting')waiting();}else{pending={blob:e.data,metadata};paint();}};
  socket.onclose=e=>{if(stopped)return;pending=null;if(e.code===1008){unauthorized=true;clearInterval(freshness);frames=[];if(currentUrl)URL.revokeObjectURL(currentUrl);currentUrl=null;onWaiting({reconnecting:false,has_frame:false,unauthorized:true});const error=new Error('Камера недоступна или сессия завершена');error.status=401;onError?.(error);return;}waiting();reconnect=setTimeout(connect,1000);};socket.onerror=()=>{};
 }
 connect();return()=>{stopped=true;clearTimeout(reconnect);clearInterval(freshness);pending=null;socket?.close();if(currentUrl)URL.revokeObjectURL(currentUrl);};
}
