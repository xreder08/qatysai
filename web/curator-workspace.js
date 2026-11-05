import {t,onLanguageChange} from './i18n.js';
const paths={attendance:'M8 5h12v16H4V5h4m0-2h8v4H8zM8 12l2 2 4-4m-6 8h8',notifications:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 13h4',schedule:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-12 4h2m4 0h2m-8 4h2',reports:'M14 3H5v18h14V8zM14 3v5h5m-11 4h8m-8 4h5'};
const titles={attendance:'Посещаемость',notifications:'Уведомления',schedule:'Расписание',reports:'Отчёты'};
const weekdays=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
const clock=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
function copy(tag,source){const el=document.createElement(tag);el.dataset.i18n=source;el.textContent=t(source);return el;}
export function initCuratorWorkspace({api,onOpen}){
 const root=document.querySelector('#recipient-workspace'),dialog=document.querySelector('#notice-panel'),noticeContent=dialog.querySelector('.notice-panel-inner');
 let enabled=false,current='attendance',schedules=[],scheduleGroup='',scheduleRevision=0;
 root.querySelectorAll('[data-curator-icon]').forEach(node=>{
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.6');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',paths[node.dataset.curatorIcon]);svg.append(path);node.append(svg);
 });
 const groupLabel=root.querySelector('.curator-controls>label:first-child');document.querySelector('#curator-group-slot').append(groupLabel);
 const stats=document.querySelector('#recipient-stats'),presence=root.querySelector('.curator-presence');presence.before(stats);
 function drawSchedule(){
  const list=document.querySelector('#curator-schedule-list');list.replaceChildren();
  const plans=schedules.filter(p=>String(p.group_id)===document.querySelector('#attendance-group').value);
  for(let day=0;day<7;day++){
   const rows=plans.filter(p=>p.weekday===day).sort((a,b)=>a.start_minute-b.start_minute);if(!rows.length)continue;
   const section=document.createElement('section');section.className='curator-schedule-day';const entries=document.createElement('div');entries.className='curator-schedule-entries';section.append(copy('h3',weekdays[day]),entries);
   for(const p of rows){const row=document.createElement('div');row.className='curator-schedule-row';const time=document.createElement('time');time.textContent=clock(p.start_minute)+' — '+clock(p.end_minute);const details=document.createElement('div'),title=document.createElement('strong');title.textContent=p.title;const room=document.createElement('small');room.append(copy('span','Кабинет'),document.createTextNode(' '+p.room));details.append(title,room);row.append(time,details);entries.append(row);}list.append(section);
  }
  if(!plans.length){const empty=document.createElement('div');empty.className='curator-view-empty';empty.append(copy('h3','Расписания пока нет'),copy('p','Администратор добавит пары для этой группы. Появления учеников уже доступны в посещаемости.'));list.append(empty);}
 }
 async function loadSchedule(){
  const revision=++scheduleRevision;const group=document.querySelector('#attendance-group').value;scheduleGroup=group;
  const list=document.querySelector('#curator-schedule-list');list.replaceChildren(copy('p','Загружаем расписание…'));
  try{const result=await api('/api/schedules');if(!enabled||revision!==scheduleRevision)return;schedules=result;scheduleGroup=group;drawSchedule();}
  catch(e){if(enabled&&revision===scheduleRevision)list.replaceChildren(copy('p',e.message));}
 }
 function syncReportGroup(){
  const selector=document.querySelector('#report-group'),group=document.querySelector('#attendance-group').value;
  if(group&&selector.value!==group&&[...selector.options].some(o=>o.value===group)){selector.value=group;selector.dispatchEvent(new Event('change'));}
 }
 function show(view,{focus=false}={}){
  if(!enabled||!titles[view])return;current=view;
  root.querySelectorAll('[data-curator-view]').forEach(p=>p.hidden=p.dataset.curatorView!==view);
  root.querySelectorAll('[data-curator-tab]').forEach(b=>{const active=b.dataset.curatorTab===view;b.classList.toggle('active',active);active?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current');});
  const title=document.querySelector('#curator-page-title');title.dataset.i18n=titles[view];title.textContent=t(titles[view]);
  document.querySelector('#report-workspace').hidden=view!=='reports';
  if(view==='reports')syncReportGroup();
  document.querySelector('#curator-report-open').hidden=view==='reports';
  onOpen?.(view);if(view==='schedule')loadSchedule();window.scrollTo({top:0,behavior:'instant'});
  if(focus){title.tabIndex=-1;title.focus({preventScroll:true});}
 }
 root.querySelectorAll('[data-curator-tab]').forEach(b=>b.onclick=()=>show(b.dataset.curatorTab,{focus:true}));
 document.querySelector('#curator-schedule-refresh').onclick=loadSchedule;
 document.querySelector('#attendance-group').addEventListener('change',()=>{if(!enabled)return;if(current==='schedule')loadSchedule();if(current==='reports')syncReportGroup();});
 onLanguageChange(()=>{if(enabled&&current==='schedule')drawSchedule();});
 return {
  show,get current(){return current;},
  setRole(role){
   enabled=role==='teacher';scheduleRevision++;
   if(enabled){document.querySelector('#curator-notices-host').append(noticeContent);document.querySelector('#curator-reports-host').append(document.querySelector('#report-workspace'));show('attendance');}
   else{
    dialog.append(noticeContent);schedules=[];scheduleGroup='';current='attendance';
    for(const id of ['curator-schedule-list','attendance-roster','recipient-stats','attendance-cameras','attendance-group','report-group'])document.querySelector('#'+id).replaceChildren();
    for(const id of ['recipient-title','lesson-status','attendance-summary']){const node=document.querySelector('#'+id);delete node.dataset.i18n;node.textContent='';}
    for(const id of ['curator-nav-count','curator-mobile-count']){const badge=document.querySelector('#'+id);badge.textContent='';badge.hidden=true;}
   }
  },
  update(data){
   for(const id of ['curator-nav-count','curator-mobile-count']){const badge=document.querySelector('#'+id);badge.textContent=String(data.unread||0);badge.hidden=!data.unread;}
   if(enabled&&current==='schedule'&&scheduleGroup!==document.querySelector('#attendance-group').value)loadSchedule();
   if(enabled&&current==='reports')syncReportGroup();
  }
 };
}
