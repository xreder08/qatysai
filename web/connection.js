import {t,onLanguageChange} from './i18n.js';

// One refresh at a time. A slow/unavailable tunnel must not accumulate polls
// or turn a temporary transport outage into a sign-out.
export function createConnection({task,onUnauthorized,onRecovered,onError}){
 const indicator=document.createElement('span');indicator.id='connection-status';indicator.hidden=true;indicator.setAttribute('role','status');indicator.setAttribute('aria-live','polite');document.querySelector('.app-header').append(indicator);
 let timer,generation=0,failures=0;
 const transient=e=>!e.status||e.status===408||e.status===429||e.status>=500;
 function draw(){indicator.textContent=t('Восстанавливаю соединение… Данные пока не обновляются.');}
 function failed(error){if(transient(error)){failures++;indicator.hidden=false;draw();}}
 function stop(){generation++;clearTimeout(timer);indicator.hidden=true;failures=0;}
 async function run(version){
  try{await task();if(version!==generation)return;const recovering=!indicator.hidden;indicator.hidden=true;failures=0;if(recovering)onRecovered?.();}
  catch(error){if(version!==generation)return;if(error.status===401){stop();onUnauthorized();return;}if(!transient(error)){onError?.(error);return;}failed(error);}
  if(version===generation)timer=setTimeout(()=>run(version),failures?Math.min(10000,2000*2**Math.min(failures-1,3)):2000);
 }
 function start(){generation++;clearTimeout(timer);const version=generation;timer=setTimeout(()=>run(version),0);}
 onLanguageChange(draw);
 return {start,stop,failed,transient};
}
