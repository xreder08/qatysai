import {api} from './capture.js';
const button=()=>document.querySelector('#push-enable'),status=()=>document.querySelector('#push-status'),testButton=()=>document.querySelector('#push-test');
let registration;
const decode=value=>Uint8Array.from(atob(value.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-value.length%4)%4)),ch=>ch.charCodeAt(0));
export async function initPush(role){
 testButton().disabled=true;
 document.querySelector('#push-controls').hidden=role!=='teacher';if(role!=='teacher')return;
 if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){
  button().disabled=true;status().textContent='На iPhone добавьте QatysAI на экран «Домой» и откройте оттуда. В этом браузере push недоступны.';return;
 }
 try{
  const config=await api('/api/push/config');if(!config.enabled){button().disabled=true;status().textContent='Push выключены на сервере. Уведомления доступны в этом кабинете.';return;}
  registration=await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;
  const current=await registration.pushManager.getSubscription();if(current)await api('/api/push/subscribe',{method:'POST',body:current.toJSON()});button().textContent=current?'Отключить уведомления':'Включить уведомления';button().disabled=false;
  testButton().disabled=!current;
  testButton().onclick=async()=>{
   testButton().disabled=true;
   try{const sub=await registration.pushManager.getSubscription();if(!sub)throw new Error('Сначала включите уведомления.');await api('/api/push/test',{method:'POST',body:{endpoint:sub.endpoint}});status().textContent='Проверка запланирована через 10 секунд. Сверните приложение, но не нажимайте «Выйти». Ноутбук и интернет должны работать.';}
   catch(error){status().textContent=error.message;}
   finally{setTimeout(async()=>{if(registration)testButton().disabled=!await registration.pushManager.getSubscription();},30000);}
  };
  status().textContent=current?'Уведомления включены на этом устройстве.':'Появления учеников, опоздания и длительное отсутствие — даже при закрытой странице. Требуется интернет.';
  button().onclick=async()=>{
   button().disabled=true;
   try{
    const existing=await registration.pushManager.getSubscription();
    if(existing){await disablePush();testButton().disabled=true;button().textContent='Включить уведомления';status().textContent='Push отключены. Уведомления остаются в кабинете.';}
    else{
     if(await Notification.requestPermission()!=='granted')throw new Error('Разрешите уведомления для QatysAI в настройках браузера.');
     const subscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:decode(config.public_key)});
     try{await api('/api/push/subscribe',{method:'POST',body:subscription.toJSON()});}catch(error){await subscription.unsubscribe();throw error;}
     button().textContent='Отключить уведомления';status().textContent='Push включены. Ноутбук с QatysAI должен работать и иметь доступ к интернету.';
     testButton().disabled=false;
    }
   }catch(error){status().textContent=error.message;}
   finally{button().disabled=false;}
  };
 }catch(error){status().textContent='Не удалось настроить push: '+error.message;}
}
export async function disablePush(){
 if(!registration)return;
 const subscription=await registration.pushManager.getSubscription();if(!subscription)return;
 try{await api('/api/push/unsubscribe',{method:'POST',body:{endpoint:subscription.endpoint}});}
 finally{await subscription.unsubscribe();}
}
