import {t} from './i18n.js';
import {noticeDesign,noticeIcon} from './notice-design.js';
// Foreground notices stay inside QatysAI; no permissions or navigation needed.
export function createNoticeBanner(root,onOpen){
 let seen=new Set(),initialized=false,timer;
 const title=document.createElement('strong'),body=document.createElement('p'),actions=document.createElement('div'),symbol=document.createElement('span'),content=document.createElement('div'),label=document.createElement('span');
 const open=document.createElement('button'),close=document.createElement('button');
 open.type=close.type='button';open.dataset.i18n='Открыть уведомления';open.textContent=t('Открыть уведомления');close.dataset.i18n='Закрыть';close.textContent=t('Закрыть');
 symbol.className='notice-symbol';content.className='notice-banner-content';actions.className='notice-banner-actions';label.className='notice-banner-label';label.textContent='QatysAI';content.append(label,title,body,actions);root.append(symbol,content);actions.append(open,close);
 function hide(){clearTimeout(timer);root.hidden=true;}
 open.onclick=()=>{hide();onOpen();};close.onclick=hide;
 return {
  update(notices){
   const key=n=>(n.source||'attendance')+':'+n.id;
   const fresh=initialized?notices.filter(n=>!seen.has(key(n))&&!n.read_at&&!n.resolved_at):[];
   seen=new Set(notices.map(key));initialized=true;
   if(!fresh.length)return;
   const newest=fresh.reduce((a,b)=>a.observed_at>=b.observed_at?a:b);
   const design=noticeDesign(newest);root.dataset.tone=design.tone;symbol.replaceChildren(noticeIcon(design.icon));
   title.textContent=t(design.title)+(fresh.length>1?' ('+fresh.length+')':'');
   body.textContent=(newest.source==='admin'?'':newest.name+'. ')+t(design.body);
   root.hidden=false;clearTimeout(timer);timer=setTimeout(hide,12000);
  },
  hide,
  reset(){seen.clear();initialized=false;hide();body.textContent='';}
 };
}
