import {t,onLanguageChange} from './i18n.js';

export function initPresentation({api,tell,onOpen}){
 const root=document.createElement('section');root.id='presentation-panel';root.className='presentation-panel';root.hidden=true;
 document.querySelector('#camera-results').before(root);
 root.innerHTML=`<div class="presentation-heading"><div><span class="eyebrow" data-i18n>УСКОРЕННЫЙ ПОКАЗ</span><h3 data-i18n>Одна пара за минуту</h3></div><button id="presentation-close" type="button" data-i18n>Скрыть</button></div>
 <p class="presentation-note" data-i18n>Человека узнаёт настоящая камера. Время и непрерывная работа камеры моделируются. Отметки и отчёты не меняются; выбранная камера на время показа работает только для сценария.</p>
 <form id="presentation-form"><div class="presentation-fields"><label data-i18n>Группа<select name="group_id" required></select></label><label data-i18n>Ученик<select name="person_id" required></select></label><label data-i18n>Камера<select name="camera_id" required></select></label><label data-i18n>Название пары<input name="title" required maxlength="100" value="Показ занятия"></label></div><button id="presentation-start" class="primary" data-i18n>Начать показ</button></form>
 <div id="presentation-live" hidden><div class="presentation-clock"><div><strong id="presentation-time">00:00</strong><span data-i18n>из 90 минут</span></div><span id="presentation-camera" role="status"></span></div><progress id="presentation-progress" max="5400" value="0" aria-label="Время сценария"></progress><p id="presentation-person"></p><div class="presentation-actions"><button id="presentation-15" type="button" data-i18n>К 15-й минуте</button><button id="presentation-plus" type="button" data-i18n>+5 минут</button><button id="presentation-90" type="button" class="primary" data-i18n>К 90-й минуте</button><button id="presentation-reset" type="button" data-i18n>Начать заново</button><button id="presentation-stop" type="button" data-i18n>Завершить показ</button></div><ol id="presentation-timeline" aria-live="polite"></ol></div>
 <p id="presentation-error" class="timetable-error" role="status"></p><details class="presentation-guide"><summary data-i18n>Как показать куратору</summary><ol><li data-i18n>На другом телефоне откройте кабинет куратора этой группы. Для push включите уведомления.</li><li data-i18n>Оставьте ученика вне кадра, начните показ и дождитесь ответа камеры. Нажмите «К 15-й минуте» — придёт предупреждение.</li><li data-i18n>Покажите ученика камере — придут появление и опоздание с количеством минут.</li><li data-i18n>Для полного пропуска начните показ заново без ученика в кадре. Нажмите «К 90-й минуте» — придёт итог всей пары.</li></ol><p data-i18n>Если ученик был замечен хотя бы раз, сообщение о пропуске всей пары не отправляется. Время ноутбука не меняется. Показ автоматически отключится через 20 минут.</p></details>`;
 const form=root.querySelector('form'),group=form.elements.group_id,person=form.elements.person_id,camera=form.elements.camera_id,output=root.querySelector('#presentation-error');
 let sources={groups:[],people:[],cameras:[]},signature='',run=null,busy=false,request=0;
 const statusLabels={lesson_missing:'Нет появления за 15 минут',lesson_absence:'Не замечен за всю пару',arrived:'Появление зафиксировано',late:'Опоздание',long_absence:'Долго не виден'};
 function copy(node,label){node.dataset.i18n=label;node.textContent=t(label);}
 function options(select,rows,label){const value=select.value;select.replaceChildren(...rows.map(row=>new Option(label(row),row.id)));if(rows.some(row=>String(row.id)===value))select.value=value;}
 function people(){options(person,sources.people.filter(p=>String(p.group_id)===group.value),p=>p.name);root.querySelector('#presentation-start').disabled=!person.value||!camera.value||busy;}
 function draw(){
  const active=!!run?.active;root.querySelector('#presentation-live').hidden=!active;form.hidden=active;
  for(const button of document.querySelectorAll('.presentation-open')){copy(button,active?'Показ включён':'Показ уведомлений');button.dataset.active=String(active);}
  if(!active)return;
  root.querySelector('#presentation-time').textContent=String(Math.floor(run.elapsed/60)).padStart(2,'0')+':'+String(run.elapsed%60).padStart(2,'0');root.querySelector('progress').value=run.elapsed;
  const indicator=root.querySelector('#presentation-camera');copy(indicator,!run.camera_online?'Нет свежего ответа камеры':!run.quality_ok?'Исправьте качество кадра':run.present?'Ученик сейчас в кадре':'Камера работает · ученик не замечен');indicator.dataset.state=run.camera_online&&run.quality_ok?(run.present?'present':'waiting'):'offline';
  const description=root.querySelector('#presentation-person');description.textContent=[run.person_name,run.group_name,run.title,run.camera_name].join(' · ')+'. '+t('Получат уведомление')+': '+run.curators.join(', ')+'. Push: '+run.push_devices+'.';
  const controls={'presentation-15':run.elapsed>=900,'presentation-90':run.completed,'presentation-plus':run.completed};
  for(const [id,disabled] of Object.entries(controls))root.querySelector('#'+id).disabled=busy||disabled||!run.camera_online||!run.quality_ok;
  for(const id of ['presentation-reset','presentation-stop'])root.querySelector('#'+id).disabled=busy;
  const list=root.querySelector('#presentation-timeline');list.replaceChildren();
  for(const notice of run.timeline){const row=document.createElement('li'),heading=document.createElement('strong'),body=document.createElement('p');heading.textContent=notice.minute+' '+t('мин')+' · '+t(statusLabels[notice.kind]||notice.kind);body.textContent=notice.message;row.dataset.resolved=notice.resolved;row.append(heading,body);list.append(row);}
  if(run.completed&&!run.timeline.some(n=>n.kind==='lesson_absence')){const row=document.createElement('li');copy(row,'Пара завершена. Ученик был замечен: уведомления о пропуске всей пары нет.');list.append(row);}
 }
 async function refresh(){if(root.hidden||busy)return;const seq=++request;try{const value=await api('/api/presentation');if(seq!==request)return;run=value;draw();}catch(e){output.textContent=e.message;}}
 async function action(work){if(busy)return;busy=true;request++;output.textContent='';draw();root.querySelector('#presentation-start').disabled=true;try{run=await work();draw();}catch(e){output.textContent=e.message;}finally{busy=false;people();draw();}}
 form.onsubmit=e=>{e.preventDefault();action(()=>api('/api/presentation',{method:'POST',body:{person_id:Number(person.value),camera_id:Number(camera.value),title:form.elements.title.value.trim()}}));};
 function advance(minute){action(()=>api('/api/presentation/advance',{method:'POST',body:{run_id:run.id,minute}}));}
 root.querySelector('#presentation-15').onclick=()=>advance(15);root.querySelector('#presentation-90').onclick=()=>advance(90);root.querySelector('#presentation-plus').onclick=()=>advance(Math.min(90,Math.floor(run.elapsed/60)+5));
 root.querySelector('#presentation-reset').onclick=()=>action(()=>api('/api/presentation',{method:'POST',body:{person_id:run.person_id,camera_id:run.camera_id,title:run.title}}));
 root.querySelector('#presentation-stop').onclick=()=>action(()=>api('/api/presentation',{method:'DELETE'}));
 root.querySelector('#presentation-close').onclick=()=>{if(run?.active){root.hidden=true;tell('Показ продолжается. Чтобы вернуть камеру в обычный режим, откройте панель и нажмите «Завершить показ».');}else root.hidden=true;};
 group.onchange=people;camera.onchange=people;onLanguageChange(draw);
 function open(){root.hidden=false;onOpen?.();refresh();root.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});}
 for(const location of [document.querySelector('.remote-panel .section-heading'),document.querySelector('.timetable-toolbar-actions')]){const button=document.createElement('button');button.type='button';button.className='presentation-open';copy(button,'Показ уведомлений');button.onclick=open;location.append(button);}
 return {open,refresh,update(data){const next=JSON.stringify([data.groups,data.people,data.cameras.map(c=>({id:c.id,name:c.name,active:c.active}))]);if(next===signature)return;signature=next;sources=data;options(group,data.groups,g=>g.name);options(camera,data.cameras.filter(c=>c.active!==false&&c.active!==0),c=>c.name);people();},clear(){request++;busy=false;run=null;root.hidden=true;signature='';sources={groups:[],people:[],cameras:[]};for(const field of [group,person,camera])field.replaceChildren();output.textContent='';draw();}};
}
