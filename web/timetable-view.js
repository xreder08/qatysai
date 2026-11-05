import {t,locale,onLanguageChange} from './i18n.js';
document.addEventListener('click',event=>{document.querySelectorAll('.timetable-menu[open]').forEach(menu=>{if(!menu.contains(event.target))menu.open=false;});});
document.addEventListener('keydown',event=>{if(event.key==='Escape')document.querySelectorAll('.timetable-menu[open]').forEach(menu=>menu.open=false);});
export const today=()=>new Date(Date.now()+5*3600000).toISOString().slice(0,10);
export const clock=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
export const weekday=day=>(new Date(day+'T12:00:00Z').getUTCDay()+6)%7;
export function copy(tag,source,raw=false){const e=document.createElement(tag);if(!raw)e.dataset.i18n=source;e.textContent=raw?source:t(source);return e;}
export function dateTitle(day){return new Intl.DateTimeFormat(locale(),{weekday:'long',day:'numeric',month:'long',timeZone:'UTC'}).format(new Date(day+'T12:00:00Z'));}
function shift(day,n){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
export function dayPicker(root,onChange){
 let day=today();root.innerHTML='<div class="timetable-date"><label data-i18n>Дата<input type="date" required></label><button type="button" data-i18n>Сегодня</button><strong></strong></div><nav class="timetable-week" aria-label="День недели" data-i18n-aria-label></nav>';
 const input=root.querySelector('input'),nav=root.querySelector('nav');input.value=day;
 function render(){root.querySelector('strong').textContent=dateTitle(day);nav.replaceChildren();for(let i=0;i<7;i++){
  const value=shift(day,i-weekday(day)),b=copy('button','');b.type='button';b.className=value===today()?'is-today':'';b.dataset.date=value;b.setAttribute('aria-pressed',String(value===day));
  b.append(copy('span',new Intl.DateTimeFormat(locale(),{weekday:'short',timeZone:'UTC'}).format(new Date(value+'T12:00:00Z')),true),copy('strong',String(Number(value.slice(-2))),true));b.onclick=()=>set(value);nav.append(b);
 }}
 function set(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return;day=value;input.value=day;render();onChange(day);}
 input.onchange=()=>set(input.value);root.querySelector('button').onclick=()=>set(today());onLanguageChange(render);render();
 return {get day(){return day;},reset(){day=today();input.value=day;render();}};
}
export function renderDay(root,data,actions={}){
 root.replaceChildren();if(!data?.lessons.length){const empty=document.createElement('div');empty.className='timetable-empty';empty.append(copy('h3','В этот день пар нет'),copy('p',actions.edit?'Добавьте предметы и время занятий для выбранной группы.':'Администратор добавит расписание для этой группы.'));root.append(empty);return;}
 const labels=document.createElement('div');labels.className='timetable-columns';for(const s of ['Пара','Время','Предмет','Кабинет',''])labels.append(copy('span',s));root.append(labels);
 for(const p of data.lessons){const row=document.createElement('article');row.className='timetable-lesson'+(p.cancelled?' is-cancelled':'');row.dataset.scheduleId=p.id;
  const n=copy('span',String(p.lesson_number),true);n.className='timetable-number';n.title=t('Пара');
  const time=document.createElement('div');time.className='timetable-time';time.append(copy('strong',clock(p.start_minute)+' — '+clock(p.end_minute),true),copy('small',String(p.end_minute-p.start_minute)+' '+t('мин'),true));
  const subject=document.createElement('div');subject.className='timetable-subject';const unnamed=/^Пара\s+\d+$/i.test(p.title);subject.append(copy('strong',unnamed?'Название предмета не задано':p.title,!unnamed));
  if(p.cancelled)subject.append(copy('small','Пара отменена'));else if(p.exception_id)subject.append(copy('small','Изменено на эту дату'));
  if(p.reason)subject.append(copy('small',p.reason,true));const room=copy('span',p.room,true);room.className='timetable-room';room.setAttribute('aria-label',t('Кабинет')+' '+p.room);
  const controls=document.createElement('div');controls.className='timetable-actions';if(actions.edit){const edit=copy('button','Изменить');edit.type='button';edit.onclick=()=>actions.edit(p);controls.append(edit);
   const menu=document.createElement('details'),summary=copy('summary','⋯',true);summary.setAttribute('aria-label',t('Действия с парой'));menu.className='timetable-menu';menu.append(summary);const items=document.createElement('div');
   for(const [label,handler] of [['Изменить пару',actions.edit],['Изменить на дату',actions.exception],...(p.exception_id?[['Вернуть обычное расписание',actions.restore]]:[]),['Удалить из расписания',actions.remove]]){const b=copy('button',label);b.type='button';if(handler===actions.edit)b.className='timetable-mobile-edit';b.onclick=()=>{menu.open=false;handler(p);};items.append(b);}menu.append(items);controls.append(menu);
  }row.append(n,time,subject,room,controls);root.append(row);
 }
}
