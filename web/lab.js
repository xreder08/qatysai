import {initMonthlyReports} from './monthly-reports.js';
import {initCuratorWorkspace} from './curator-workspace.js';
import {initScheduleTemplate} from './schedule-template.js';
import {initAdminUI,setAdminRole,confirmAction,withButton} from './admin-ui.js';
import {t,language,locale,onLanguageChange} from './i18n.js';
import {mountGroupPicker,selectedGroups,clearGroups,requireGroups} from './group-picker.js';
import {attachNoticeSwipe} from './notice-swipe.js';
import {noticeDesign,noticeIcon} from './notice-design.js';
import {createNoticeBanner} from './in-app-notices.js';
import {initPush,disablePush} from './push.js';
import {api,openCamera,stopCamera,jpeg,recognitionLoop,drawFaces,watchPreview,previewLoop} from './capture.js';
const $=s=>document.querySelector(s),message=$('#message');
const inAppNotice=createNoticeBanner($('#in-app-notice'),()=>openNoticePanel());
const curatorWorkspace=initCuratorWorkspace({api,onOpen:()=>inAppNotice.hide()});
const scheduleTemplate=initScheduleTemplate({api,onSaved:async()=>{await renderSchedule();}});
const monthlyReports=initMonthlyReports({api});
let noticeFilter='all',noticeData=null,noticeSnapshot='';
initAdminUI();
let scanPerson=null;
let scanTimer,scanController,scanVersion=0,stepDeadline=0,voiceState='',voiceReminder=false,voiceChanged=0;
let stopLocalDirect,localVideoFps=0,localAiTimes=[];let stopLocalPreview;let remoteTimer,remoteBusy=false;const remoteCards=new Map();
let attendanceData,attendanceLoading=false;let me,groups=[],people=[],cameras=[],recentEvents=[],accounts=[],toastTimer,currentTab='observe',poll,stopObserve,device,enrollment,sampleCount=0,lastResult;
const date=value=>new Date(value*1000).toLocaleString(locale(),{timeZone:'Asia/Qyzylorda'});
function tell(value,error=false){clearTimeout(toastTimer);setText(message,value);message.classList.toggle('error',error);if(value&&!error)toastTimer=setTimeout(()=>setText(message,''),5000);}
function setText(node,value,translate=true){const source=value==null?'':String(value);if(translate){node.dataset.i18n=source;node.textContent=t(source);}else{delete node.dataset.i18n;node.textContent=source;}return node;}
function text(tag,value,translate=true){return setText(document.createElement(tag),value,translate);}
function uiOption(label,value){const option=new Option(t(label),value);option.dataset.i18n=label;return option;}
function showCredentials(result){const target=$('#account-credentials');target.replaceChildren(text('span','Пользователь создан.'),document.createTextNode(' '),text('span','Логин:'),document.createTextNode(' '),text('strong',result.login,false),document.createTextNode(' · '),text('span','Пароль:'),document.createTextNode(' '),text('code',result.password,false),document.createTextNode(' '),text('span','Показываем один раз — передайте лично.'));target.hidden=false;}
function tokenKey(){return 'ai-camera-desktop-device-v1';}
function readDevice(){try{return JSON.parse(localStorage.getItem(tokenKey()));}catch{return null;}}
function stopObservation(){stopLocalDirect?.();stopLocalDirect=null;stopLocalPreview?.();stopLocalPreview=null;stopObserve?.();stopObserve=null;stopCamera($('#observe-video'));$('#observe-boxes').replaceChildren();$('#observe-start').disabled=false;$('#observe-stop').disabled=true;$('#observe-placeholder').hidden=false;}
async function cancelEnrollment(){scanPerson=null;scanVersion++;clearTimeout(scanTimer);scanController?.abort();window.speechSynthesis?.cancel();$('#registration-scan').classList.remove('active');const id=enrollment;enrollment=null;stopCamera($('#register-video'));if(id)await api('/api/enroll/'+encodeURIComponent(id),{method:'DELETE'}).catch(()=>{});$('#registration-scan').hidden=true;$('#registration-done').hidden=true;$('#registration-form-panel').hidden=false;}
async function showTab(name,scanOnly=false){if(name!==currentTab){stopObservation();await cancelEnrollment();}currentTab=name;if(scanOnly)$('#registration-form-panel').hidden=true;const titles={reports:['Отчёты','Посещаемость за выбранный период.'],schedule:['Расписание','Автоматические пары и перемены.'],observe:['Наблюдение','Подключённые камеры и люди в кадре.'],people:['Люди','Участники, группы и сроки хранения данных.'],groups:['Группы','Группы учеников и назначение на пары.'],events:['События','Когда и где камера увидела человека.'],cameras:['Камеры','Подключайте телефон и управляйте доступом.'],accounts:['Пользователи','Кураторы и родители.'],register:['Регистрация','Пять ракурсов. Образцы собираются автоматически.']};setText($('#page-title'),titles[name][0]);$('#page-description').textContent='';$('#page-description').hidden=true;$('#account-credentials').hidden=true;$('#account-credentials').textContent='';if(name!=='observe')clearRemote();else startRemote();document.querySelectorAll('[data-panel]').forEach(p=>p.hidden=p.dataset.panel!==name);document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));window.scrollTo(0,0);tell('');await refresh();}
document.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>showTab(b.dataset.tab).catch(e=>tell(e.message,true))));
async function signedIn(){me=await api('/api/me');showAuthView(false,false);$('#signup-form').reset();setAdminRole(me.role);curatorWorkspace.setRole(me.role);$('#login-panel').hidden=true;$('#logout').hidden=false;$('#workspace').hidden=me.role!=='admin';$('#recipient-workspace').hidden=me.role!=='teacher';$('#parent-workspace').hidden=me.role!=='parent';
 if(me.role==='admin'){$('.workspace-content').append($('#report-workspace'));$('#model-status').textContent=`Модель ${me.model} · детектор ${me.det_size} px · вычисления на компьютере`;await showTab(currentTab);}
 else{if(me.role==='teacher'){initPush(me.role);}$('#report-workspace').hidden=true;clearRemote();await refreshPortal();}
 clearInterval(poll);poll=setInterval(()=>refresh().catch(e=>{if(e.status===401)loggedOut();else tell(e.message,true);}),2000);
}
function loggedOut(){monthlyReports.clear();document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());$('#camera-add-dialog').close();setAdminRole('');curatorWorkspace.setRole('');paintCache.clear();$('#notice-panel').close();noticeSnapshot='';noticeData=null;inAppNotice.reset();$('#notice-badge').hidden=true;$('#recipient-notifications').replaceChildren();$('#curator-statistics').replaceChildren();$('#parent-workspace').hidden=true;$('#parent-children').replaceChildren();$('#parent-events').replaceChildren();$('#parent-notifications').replaceChildren();$('#parent-notices').open=false;statisticsGroup='';statisticsAt=0;$('#report-workspace').hidden=true;$('#report-people').replaceChildren();$('#report-details').replaceChildren();me=null;clearRemote();clearInterval(poll);stopObservation();cancelEnrollment();$('#workspace').hidden=true;$('#recipient-workspace').hidden=true;$('#login-panel').hidden=false;$('#logout').hidden=true;$('#account-credentials').textContent='';people=[];groups=[];cameras=[];accounts=[];recentEvents=[];scheduleTemplate.updateGroups([]);for(const id of ['people-list','camera-list','event-list','account-list','group-list','group-names','registration-summary','duplicate-warning'])$('#'+id).replaceChildren();$('#registration-form').reset();$('#account-form').reset();$('#signup-form').reset();showAuthView(false,false);clearGroups($('#account-scope'));}
$('#login-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{await api('/api/auth/login',{method:'POST',body:Object.fromEntries(new FormData(e.target))});await signedIn();tell('Вход выполнен');$('#login-form').elements.password.value='';}catch(error){tell(error.message,true);}finally{b.disabled=false;}});
function showAuthView(signup,focus=true){$('#login-view').hidden=signup;$('#signup-view').hidden=!signup;$('#signup-open').setAttribute('aria-expanded',String(signup));setText($('#signup-status'),'');$('#signup-status').hidden=true;$('#signup-form').elements.password_confirmation.removeAttribute('aria-invalid');if(focus)(signup?$('#signup-form').elements.name:$('#login-form').elements.login).focus({preventScroll:true});}
function signupError(value){setText($('#signup-status'),value);$('#signup-status').hidden=!value;}
$('#signup-open').onclick=()=>showAuthView(true);
$('#signup-back').onclick=()=>showAuthView(false);
$('#signup-form').addEventListener('input',()=>{$('#signup-form').elements.password_confirmation.removeAttribute('aria-invalid');signupError('');});
$('#signup-form').addEventListener('submit',async event=>{
 event.preventDefault();const form=event.target,password=form.elements.password.value;
 if(password!==form.elements.password_confirmation.value){signupError('Пароли не совпадают.');form.elements.password_confirmation.setAttribute('aria-invalid','true');form.elements.password_confirmation.focus();return;}
 const payload={name:form.elements.name.value.trim(),login:form.elements.login.value.trim(),password,role:form.elements.role.value};
 await withButton(event.submitter||form.querySelector('[type=submit]'),async()=>{
  let created=false;signupError('');
  try{await api('/api/auth/register',{method:'POST',body:payload});created=true;await api('/api/auth/login',{method:'POST',body:{login:payload.login,password:payload.password}});await signedIn();$('#login-form').elements.password.value='';tell('Аккаунт создан');}
  catch(error){if(created){$('#login-form').elements.login.value=payload.login;$('#login-form').elements.password.value='';form.elements.password.value='';form.elements.password_confirmation.value='';showAuthView(false);tell('Аккаунт создан. Войдите с указанным логином и паролем.',true);}else signupError(error.message);}
 });
});
$('#logout').addEventListener('click',async()=>{try{if(me?.role==='teacher')await disablePush().catch(()=>{});await cancelEnrollment();await api('/api/auth/logout',{method:'POST'});loggedOut();tell('Вы вышли');}catch(e){tell(e.message,true);}});
const paintCache=new Map();
function paintAllowed(key,value,root){
 const focused=document.activeElement;
 if(root?.contains(focused)&&focused.matches('input,select,textarea,[contenteditable=true]'))return false;
 if(root?.querySelector('[data-dirty=true],details[open]')||root?.matches('[data-dirty=true]'))return false;
 if(key==='people'&&document.querySelector('.admin-row-menu:popover-open'))return false;
 const signature=JSON.stringify(value);if(paintCache.get(key)===signature)return false;paintCache.set(key,signature);return true;
}
function markEditorDirty(event){const editor=event.target.closest('.camera-class-config,.account-row,#alert-policy-form');if(editor)editor.dataset.dirty='true';}
document.addEventListener('input',markEditorDirty);document.addEventListener('change',markEditorDirty);
function syncGroupOptions(){
 scheduleTemplate.updateGroups(groups);
 for(const select of document.querySelectorAll('select.groups')){
  if(!paintAllowed('groups-select-'+(select.closest('form')?.id||select.name),groups,select))continue;
  const value=select.value,all=select.name==='group_id'&&select.closest('#camera-form');select.replaceChildren(uiOption(all?'Без назначения группы':'Без группы',''),...groups.map(g=>new Option(g.name,g.id)));select.value=value;
 }
 if(paintAllowed('group-names',groups,$('#group-names')))$('#group-names').replaceChildren(...groups.map(g=>new Option(g.name,g.name)));
}
function personActionMenu(trigger,buttons,id){
 const menu=document.createElement('div');menu.id='person-menu-'+id;menu.className='admin-row-menu';menu.setAttribute('popover','auto');menu.setAttribute('role','menu');menu.setAttribute('aria-label','Другие действия');
 trigger.type='button';trigger.className='admin-menu-button';trigger.setAttribute('popovertarget',menu.id);trigger.setAttribute('aria-haspopup','menu');trigger.setAttribute('aria-expanded','false');
 for(const button of buttons){button.type='button';button.setAttribute('role','menuitem');menu.append(button);}
 menu.addEventListener('toggle',event=>{const open=event.newState==='open';trigger.setAttribute('aria-expanded',String(open));if(open){const rect=trigger.getBoundingClientRect();menu.style.left=Math.max(12,Math.min(innerWidth-menu.offsetWidth-12,rect.right-menu.offsetWidth))+'px';menu.style.top=(rect.bottom+menu.offsetHeight+12>innerHeight?Math.max(12,rect.top-menu.offsetHeight-6):rect.bottom+6)+'px';}});
 menu.addEventListener('click',event=>{if(event.target.closest('button'))menu.hidePopover();});
 menu.addEventListener('keydown',event=>{if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;event.preventDefault();const items=[...menu.querySelectorAll('button')],i=items.indexOf(document.activeElement);items[event.key==='Home'?0:event.key==='End'?items.length-1:(i+(event.key==='ArrowDown'?1:-1)+items.length)%items.length]?.focus();});
 return menu;
}
async function refresh(){
 if(document.hidden||!me)return;
 if(me.role!=='admin'){await refreshPortal();return;}
 [groups,people,cameras]=await Promise.all([api('/api/groups'),api('/api/persons'),api('/api/cameras')]);
 const pending=people.filter(p=>p.needs_reenroll).length;$('#model-migration-notice').hidden=!pending;$('#model-migration-text').textContent='Новая модель: '+me.model+'. Участников для повторного скана: '+pending+'. Откройте «Люди» → «Обновить биометрию». До скана старые образцы не используются; история сохранена.';
 syncGroupOptions();reportGroups(groups);renderPeople();if(!(document.activeElement?.closest('.camera-class-config')&&['SELECT','INPUT'].includes(document.activeElement.tagName)))renderCameras();renderGroups();refreshScope();if(currentTab==='events'){recentEvents=await api('/api/events');renderEvents(recentEvents);}if(currentTab==='accounts'){accounts=await api('/api/accounts');if(!($('#account-list').contains(document.activeElement)&&document.activeElement.tagName==='SELECT'))renderAccounts();}
 if(currentTab==='observe')await renderCameraResults();
 if(currentTab==='schedule')await renderSchedule();
}
function renderPeople(force=false){
 const filter=$('#people-search').value.toLowerCase(),body=$('#people-list'),groupFilter=$('#people-group-filter'),selected=groupFilter.value;
 if(force)document.querySelector('.admin-row-menu:popover-open')?.hidePopover();if(!paintAllowed('people',[people,groups,filter,selected],force?null:body))return;
 groupFilter.replaceChildren(uiOption('Все группы',''),...groups.map(g=>new Option(g.name,g.id)));groupFilter.value=selected;
 body.replaceChildren();for(const p of people.filter(p=>(p.name+' '+(p.group_name||'')).toLowerCase().includes(filter)&&(!selected||String(p.group_id)===selected))){
  const row=document.createElement('tr');row.append(text('td',p.name,false));const groupCell=document.createElement('td'),select=document.createElement('select');select.setAttribute('aria-label','Группа участника '+p.name);select.append(uiOption('Без группы',''),...groups.map(g=>new Option(g.name,g.id)));select.value=p.group_id||'';select.addEventListener('change',async()=>{try{await api('/api/persons/'+p.id+'/group',{method:'PATCH',body:{group_id:select.value?Number(select.value):null}});await refresh();tell('Группа обновлена');}catch(e){tell(e.message,true);select.value=p.group_id||'';}});groupCell.append(select);const history=document.createElement('details'),summary=text('summary','История групп'),historyBody=document.createElement('div');history.append(summary,historyBody);history.ontoggle=async()=>{if(!history.open)return;try{const changes=await api('/api/persons/'+p.id+'/groups-history');historyBody.replaceChildren(...changes.map(m=>text('small',(m.group_name||'Без группы')+' · '+date(m.started_at)+' → '+(m.ended_at?date(m.ended_at):'сейчас'))));}catch(err){setText(historyBody,err.message);}};groupCell.append(history);row.append(groupCell);
  const samplesCell=text('td',p.samples+' образцов');if(p.needs_reenroll)samplesCell.append(text('p','Нужен новый скан для '+me.model));row.append(samplesCell,text('td',date(p.expires),false));const td=document.createElement('td'),button=text('button','Удалить');button.className='danger';button.addEventListener('click',async()=>{if(!await confirmAction('Удалить '+p.name+' и его эмбеддинги и события?'))return;try{await api('/api/persons/'+p.id,{method:'DELETE'});await refresh();tell('Данные участника удалены');}catch(e){tell(e.message,true);}});const details=text('button','Редактировать');details.onclick=()=>openPersonDetails(p).catch(e=>tell(e.message,true));const rescan=text('button','Скан лица');rescan.className='secondary';rescan.title='Обновить биометрию без заполнения анкеты';rescan.setAttribute('aria-label','Обновить биометрию: '+p.name);rescan.onclick=async()=>{rescan.disabled=true;try{await beginReenrollment(p);}catch(e){tell(e.message,true);}finally{rescan.disabled=false;}};td.className='person-actions-cell';const actions=document.createElement('div');actions.className='person-actions';details.title='Изменить анкету ученика';button.title='Удалить ученика и его данные';const demo=text('button','Сообщить об отсутствии');demo.type='button';demo.title='Отправить сообщение куратору; отметки посещаемости не меняются';demo.onclick=async()=>{demo.disabled=true;try{const result=await api('/api/persons/'+p.id+'/demo-absence',{method:'POST'});tell('Сообщение отправлено в кабинет куратора.'+(result.push_devices?' Push отправляется на '+result.push_devices+' устройств.':' Для push куратор должен включить уведомления.'));}catch(e){tell(e.message,true);}finally{demo.disabled=false;}};const more=text('button','Ещё');more.setAttribute('aria-label','Ещё: '+p.name);const menu=personActionMenu(more,[demo,button],p.id);actions.append(details,rescan,more,menu);td.append(actions);row.append(td);const labels=['Ученик','Группа','Биометрия','Удаление данных','Действия'];[...row.children].forEach((cell,i)=>cell.dataset.label=labels[i]);body.append(row);
 }if(!body.children.length){const row=document.createElement('tr'),td=text('td',people.length?'Ничего не найдено':'Участников пока нет');td.colSpan=5;td.className='empty-state';row.append(td);const labels=['Ученик','Группа','Биометрия','Удаление данных','Действия'];[...row.children].forEach((cell,i)=>cell.dataset.label=labels[i]);body.append(row);}
}
$('#people-group-filter').addEventListener('change',renderPeople);
$('#people-search').addEventListener('input',renderPeople);
function renderCameras(){
 const container=$('#camera-list');loadAlertPolicy().catch(e=>tell(e.message,true));
 const snapshot=[cameras.map(({last_seen,...c})=>({...c,online:!!(last_seen&&Date.now()/1000-last_seen<15)})),groups];
 if(!paintAllowed('cameras',snapshot,container))return;
 container.replaceChildren();
 for(const c of cameras){
  const row=document.createElement('div');row.className='device-row camera-admin-row';row.dataset.cameraId=c.id;
  const header=document.createElement('div');header.className='camera-row-header';
  const content=document.createElement('div');content.className='device-content camera-row-content';
  const title=document.createElement('div');title.className='camera-row-title';
  const online=c.active&&c.last_seen&&Date.now()/1000-c.last_seen<15;
  const badge=text('span',!c.active?'Отозвана':online?'Онлайн':'Ожидает');badge.className='status-pill'+(online?' online':'');
  title.append(text('strong',c.name,false),badge);
  content.append(title,text('p',(c.room?'Кабинет / место: '+c.room:'Место не назначено')+' · '+(groups.find(g=>g.id===c.group_id)?.name||'Без группы')));
  const actions=document.createElement('div');actions.className='camera-row-actions';
  const settings=document.createElement('details');settings.className='camera-settings';settings.id='camera-settings-'+c.id;
  const summary=text('summary','Параметры камеры '+c.name);summary.tabIndex=-1;settings.append(summary);
  const configure=text('button','Настроить');configure.type='button';configure.className='camera-configure-button';configure.setAttribute('aria-controls',settings.id);configure.setAttribute('aria-expanded','false');configure.setAttribute('aria-label','Настроить камеру '+c.name);
  configure.onclick=()=>{settings.open=!settings.open;};
  settings.addEventListener('toggle',()=>{configure.setAttribute('aria-expanded',String(settings.open));setText(configure,settings.open?'Свернуть':'Настроить');});
  const config=document.createElement('form');config.className='camera-class-config';
  const fields=document.createElement('div');fields.className='camera-settings-fields';
  const addField=(caption,control)=>{const label=text('label',caption);label.append(control);fields.append(label);};
  const room=document.createElement('input');room.value=c.room||'';room.maxLength=100;room.placeholder='Например, 203';room.setAttribute('aria-label','Кабинет камеры '+c.name);
  const role=document.createElement('select');role.setAttribute('aria-label','Роль камеры '+c.name);role.append(uiOption('Кабинет — посещаемость','class'),uiOption('Вход — прибытие','entrance'),uiOption('Общая — наблюдение','general'));role.value=c.role||(c.class_camera?'class':'general');
  const group=document.createElement('select');group.setAttribute('aria-label','Группа камеры '+c.name);group.append(uiOption('Без назначения группы',''),...groups.map(g=>new Option(g.name,g.id)));group.value=c.group_id||'';
  role.onchange=()=>{group.disabled=role.value==='entrance';if(role.value==='entrance')group.value='';};role.onchange();
  addField('Кабинет / место',room);addField('Назначение',role);addField('Группа для отметок',group);
  const note=text('p','Назначение влияет на посещаемость. Камера распознаёт всех зарегистрированных участников.');note.className='camera-settings-note';
  const controls=document.createElement('div');controls.className='camera-settings-actions';
  const save=text('button','Сохранить настройки');save.type='submit';save.className='primary';
  const cancel=text('button','Отмена');cancel.type='button';cancel.onclick=()=>{room.value=c.room||'';role.value=c.role||(c.class_camera?'class':'general');group.value=c.group_id||'';role.onchange();delete config.dataset.dirty;settings.open=false;};
  controls.append(save,cancel);config.append(fields,note,controls);settings.append(config);
  config.addEventListener('submit',async event=>{event.preventDefault();await withButton(save,async()=>{try{await api('/api/cameras/'+c.id+'/class',{method:'PATCH',body:{group_id:group.value?Number(group.value):null,class_camera:role.value==='class',role:role.value,room:room.value}});delete config.dataset.dirty;settings.open=false;await refresh();tell('Настройки камеры сохранены');}catch(e){tell(e.message,true);}});});
  const menuButtons=[];
  if(c.active){const revoke=text('button','Отозвать доступ');revoke.onclick=async()=>{if(!await confirmAction('Отозвать доступ камеры «'+c.name+'»? Телефон перестанет передавать видео.',{title:'Отозвать доступ',confirmLabel:'Отозвать'}))return;await withButton(revoke,async()=>{try{await api('/api/cameras/'+c.id+'/revoke',{method:'POST'});await refresh();tell('Доступ камеры отозван');}catch(e){tell(e.message,true);}});};menuButtons.push(revoke);}
  const remove=text('button','Удалить камеру');remove.className='danger';remove.onclick=async()=>{if(!await confirmAction('Удалить камеру «'+c.name+'»? Доступ телефона закроется. Прошлые события сохранятся.'))return;await withButton(remove,async()=>{try{await api('/api/cameras/'+c.id,{method:'DELETE'});await refresh();tell('Камера удалена');}catch(e){tell(e.message,true);}});};menuButtons.push(remove);
  const more=text('button','Ещё');more.setAttribute('aria-label','Ещё действия камеры '+c.name);
  const menu=personActionMenu(more,menuButtons,'camera-'+c.id);menu.addEventListener('toggle',event=>{if(event.newState==='open')row.dataset.dirty='true';else delete row.dataset.dirty;});
  actions.append(configure,more,menu);header.append(content,actions);row.append(header,settings);container.append(row);
 }
 if(!cameras.length){const empty=text('p','Камер пока нет. Добавьте первое устройство.');empty.className='empty-state';container.append(empty);}
}
function calendarKey(t){const d=new Date(t*1000);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function filteredEvents(){const search=$('#event-search').value.trim().toLowerCase(),day=$('#event-date').value;return recentEvents.filter(e=>(!day||calendarKey(e.observed_at)===day)&&(!search||(e.name+' '+e.camera+' '+e.room).toLowerCase().includes(search)));}
function renderEvents(events){recentEvents=events;const body=$('#event-list');body.replaceChildren();for(const e of filteredEvents()){const row=document.createElement('tr');for(const value of [date(e.observed_at),e.name,e.camera,e.room||'—',e.similarity.toFixed(3)])row.append(text('td',value,false));body.append(row);}if(!body.children.length){const row=document.createElement('tr'),cell=text('td','Событий пока нет');cell.colSpan=6;cell.className='empty-state';row.append(cell);body.append(row);}}
$('#event-search').addEventListener('input',()=>renderEvents(recentEvents));$('#event-date').addEventListener('change',()=>renderEvents(recentEvents));$('#event-filter-clear').addEventListener('click',()=>{$('#event-search').value='';$('#event-date').value='';renderEvents(recentEvents);});
$('#events-export').addEventListener('click',()=>{const rows=[['Время','Участник','Камера','Место','Сходство'],...filteredEvents().map(e=>[date(e.observed_at),e.name,e.camera,e.room,e.similarity])];const csv='\ufeff'+rows.map(row=>row.map(value=>'"'+String(value??'').replace(/^[=+@-]/,"'").replaceAll('"','""')+'"').join(';')).join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='ai-camera-events.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
function renderGroups(){const root=$('#group-list');if(!paintAllowed('groups',[groups,people.map(p=>p.group_id),cameras.map(c=>c.group_id)],root))return;root.replaceChildren();for(const g of groups){const row=document.createElement('div');row.className='group-row';const content=document.createElement('div');content.className='device-content';content.append(text('strong',g.name,false),text('p',people.filter(p=>p.group_id===g.id).length+' участников · '+cameras.filter(c=>c.group_id===g.id).length+' камер'));row.append(content);root.append(row);}if(!groups.length)root.append(text('p','Создайте первую группу справа.'));}
for(const id of ['people-register'])$('#'+id).addEventListener('click',()=>{const f=$('#registration-form');f.reset();$('#reenroll-notice').hidden=true;$('#registration-done').hidden=true;$('#registration-form-panel').hidden=false;checkForm();});
for(const [id,tab] of [['people-register','register']])$('#'+id).addEventListener('click',()=>showTab(tab));
function accountPickerOptions(role,name){const parent=role==='parent';return{label:name?(parent?'Дети родителя ':'Группы куратора ')+name:(parent?'Дети':'Группы'),title:parent?'Дети':'Группы',translate:t,kind:parent?'persons':'groups',help:!name,hint:parent?'Нажмите на нужные имена. Можно выбрать несколько.':'Нажмите на нужные группы. Можно выбрать несколько.',empty:parent?'Ученики пока не зарегистрированы. Добавьте их в разделе «Люди».':'Групп пока нет. Добавьте их в разделе «Группы».',required:parent?'Выберите хотя бы одного ребёнка.':'Выберите хотя бы одну группу.',emptyRequired:parent?'Сначала зарегистрируйте ученика в разделе «Люди».':'Сначала добавьте группу в разделе «Группы».',countText:count=>'Выбрано: '+count};}
function refreshScope(){const role=$('#account-role').value,host=$('#account-scope'),items=role==='parent'?people:groups;if(!paintAllowed('account-scope',[role,items],host))return;mountGroupPicker(host,items,accountPickerOptions(role));}
$('#account-role').addEventListener('change',()=>{clearGroups($('#account-scope'));paintCache.delete('account-scope');refreshScope();});
function renderAccounts(){
 const root=$('#account-list');if(!paintAllowed('accounts',[accounts,groups,people.map(p=>({id:p.id,name:p.name}))],root))return;root.replaceChildren();
 for(const account of accounts){
  const parent=account.role==='parent',row=document.createElement('div');row.className='account-row';row.dataset.accountId=account.id;row.dataset.accountRole=account.role;
  const content=document.createElement('div');content.className='device-content';const heading=document.createElement('div');heading.className='account-name-line';const role=text('span',parent?'Родитель':'Куратор');role.className='account-role-pill';heading.append(text('strong',account.name,false),role);content.append(heading,text('p',account.login,false));if(!(parent?account.people:account.groups).length){const empty=text('span','Нет назначений');empty.className='account-assignment-empty';content.append(empty);}
  const assignment=document.createElement('div');assignment.className='account-group-picker';mountGroupPicker(assignment,parent?people:groups,{...accountPickerOptions(account.role,account.name),selected:(parent?account.people:account.groups).map(item=>item.id)});
  const actions=document.createElement('div');actions.className='account-edit-actions';
  const save=text('button',parent?'Сохранить детей':'Сохранить группы');save.type='button';save.addEventListener('click',()=>withButton(save,async()=>{
   if(!requireGroups(assignment))return;
   try{await api('/api/accounts/'+account.id+(parent?'/persons':'/groups'),{method:'PATCH',body:parent?{person_ids:selectedGroups(assignment)}:{group_ids:selectedGroups(assignment)}});delete row.dataset.dirty;tell(t(parent?'Дети сохранены':'Группы сохранены'));await refresh();}catch(e){tell(e.message,true);}
  }));
  const push=text('button','Проверить push');push.type='button';push.addEventListener('click',()=>withButton(push,async()=>{
   try{const result=await api('/api/accounts/'+account.id+'/push-test',{method:'POST'});tell(result.push_devices?'Сообщение добавлено в кабинет куратора. Push отправляется на '+result.push_devices+' устройств.':'Сообщение добавлено в кабинет куратора. Для push куратор должен включить уведомления на своём устройстве.');}catch(e){tell(e.message,true);}
  }));
  const remove=text('button','Удалить пользователя');remove.type='button';remove.className='danger';remove.addEventListener('click',()=>withButton(remove,async()=>{
   if(!await confirmAction(t('Удалить кабинет «{name}» и его уведомления?',{name:account.name})))return;
   try{await api('/api/accounts/'+account.id,{method:'DELETE'});await refresh();tell('Кабинет удалён');}catch(e){tell(e.message,true);}
  }));
  actions.append(save);if(!parent)actions.append(push);content.append(assignment,actions);row.append(content,remove);root.append(row);
 }
 if(!accounts.length)root.append(text('p','Пользователей пока нет. Создайте кабинет и назначьте группы или детей.'));
}
$('#account-form').addEventListener('submit',async e=>{
 e.preventDefault();if(!requireGroups($('#account-scope')))return;
 const button=e.submitter||e.target.querySelector('button[type="submit"],button.primary');
 await withButton(button,async()=>{
  try{const data=Object.fromEntries(new FormData(e.target)),ids=selectedGroups($('#account-scope'));data.person_ids=data.role==='parent'?ids:[];data.group_ids=data.role==='parent'?[]:ids;const result=await api('/api/accounts',{method:'POST',body:data});e.target.reset();clearGroups($('#account-scope'));paintCache.delete('account-scope');showCredentials(result);await refresh();tell(t('Пользователь создан'));}catch(e){tell(e.message,true);}
 });
});
async function refreshPortal(){const data=await api('/api/portal');if(me.role==='parent'){renderParentPortal(data);return;}$('#recipient-role').textContent=t('КАБИНЕТ КУРАТОРА');$('#recipient-title').textContent=t('Здравствуйте, {name}',{name:me.name});
 inAppNotice.update(data.notifications);if(curatorWorkspace.current==='notifications')inAppNotice.hide();renderCuratorNotices(data);reportGroups(data.groups||[]);const selector=$('#attendance-group'),chosen=selector.value;selector.replaceChildren(...(data.groups||[]).map(g=>new Option(g.name,g.id)));selector.value=chosen&&[...selector.options].some(o=>o.value===chosen)?chosen:(selector.options[0]?.value||'');curatorWorkspace.update(data);await refreshAttendance();}
function renderParentPortal(data){
 $('#parent-greeting').textContent=t('Здравствуйте, {name}',{name:me.name});
 const children=$('#parent-children'),events=$('#parent-events'),notices=$('#parent-notifications'),notifications=data.notifications||[];
 if(paintAllowed('parent-people',data.people||[],children)){
  children.replaceChildren();
  for(const child of data.people||[]){
   const card=document.createElement('article');card.className='card parent-child-card';card.dataset.personId=child.id;
   const identity=document.createElement('div');identity.className='parent-child-identity';const initials=text('span',child.name.split(/\s+/).filter(Boolean).slice(0,2).map(part=>part[0]).join('').toUpperCase(),false);initials.className='parent-child-initials';initials.setAttribute('aria-hidden','true');
   const heading=document.createElement('div');heading.append(text('h2',child.name,false),text('p',t('Группа: {name}',{name:child.group_name||t('Без группы')}),false));identity.append(initials,heading);
   const seen=document.createElement('div');seen.className='parent-last-seen';seen.append(text('span','Последнее появление'),text('strong',child.last_seen?date(child.last_seen):t('Пока нет обнаружений'),false));card.append(identity,seen);children.append(card);
  }
  if(!children.children.length)children.append(text('p','Дети пока не назначены. Обратитесь к администратору.'));
 }
 if(paintAllowed('parent-events',data.events||[],events)){
  events.replaceChildren();
  for(const event of data.events||[]){const row=document.createElement('div');row.className='parent-event';const content=document.createElement('div');content.append(text('strong',event.name,false),text('small',event.room||t('Зафиксировано камерой'),false));row.append(content,text('time',date(event.observed_at),false));events.append(row);}
  if(!events.children.length)events.append(text('p','Камера ещё не фиксировала появлений.'));
 }
 const unread=data.unread||0;$('#notice-badge').hidden=false;$('#notice-badge').textContent=t('Уведомления')+(unread?' · '+unread:'');$('#parent-notice-count').textContent=unread?t('Новых: {count}',{count:unread}):'';$('#parent-notice-clear').hidden=!notifications.length;
 inAppNotice.update(notifications.map(n=>({...n,message:t('Зафиксировано камерой')+(n.room?' · '+n.room:'')})));
 if(paintAllowed('parent-notifications',notifications,notices)){
  notices.replaceChildren();
  for(const notification of notifications){
   const row=document.createElement('article');row.className='parent-notification'+(!notification.read_at?' unread':'');row.dataset.notificationId=notification.id;
   const content=document.createElement('div');content.className='parent-notification-content';content.append(text('strong',notification.name,false),text('p','Зафиксировано камерой'),text('small',date(notification.observed_at)+(notification.room?' · '+notification.room:''),false));
   const actions=document.createElement('div');actions.className='parent-notification-actions';
   if(!notification.read_at){const read=text('button','Отметить прочитанным');read.type='button';read.onclick=()=>withButton(read,async()=>{try{await api('/api/notifications/'+notification.id+'/read',{method:'POST'});await refreshPortal();}catch(error){tell(error.message,true);}});actions.append(read);}
   const remove=text('button','Удалить');remove.type='button';remove.setAttribute('aria-label',t('Удалить уведомление'));const dismiss=()=>withButton(remove,async()=>{try{await api('/api/notifications/'+notification.id,{method:'DELETE'});await refreshPortal();}catch(error){tell(error.message,true);}});remove.onclick=dismiss;attachNoticeSwipe(row,dismiss);actions.append(remove);row.append(content,actions);notices.append(row);
  }
  if(!notifications.length)notices.append(text('p','Уведомлений пока нет'));
 }
}
$('#parent-notice-clear').onclick=()=>withButton($('#parent-notice-clear'),async()=>{if(me?.role!=='parent')return;try{await api('/api/notifications',{method:'DELETE'});await refreshPortal();}catch(error){tell(error.message,true);}});
function faceRows(container,faces){container.replaceChildren();for(const f of faces){const row=document.createElement('div');row.className='face-row';row.append(text('strong',f.name||({confirming:'Подтверждаю',uncertain:'Не уверен',unknown:'Не зарегистрирован'}[f.status]),!f.name),text('small',`Лицо ${f.quality.width_px} px · сходство ${f.similarity.toFixed(3)}${f.reason?' · '+f.reason:''}`));if(f.group_hint||f.group_name){const group=text('small',f.group_hint||'Группа: '+f.group_name);if(f.other_group)group.className='other-group';row.append(group);}if($('#debug').checked)row.append(text('p',`Трек ${f.track_id} · det ${f.quality.det_score} · blur ${f.quality.blur} · свет ${f.quality.brightness} · запас ${f.margin.toFixed(3)}`));container.append(row);}if(!faces.length)container.append(text('p','Лиц пока нет'));}
function clearRemote(){clearTimeout(remoteTimer);remoteTimer=null;for(const card of remoteCards.values())card.stop?.();remoteCards.clear();$('#camera-results').replaceChildren();}
function startRemote(){clearTimeout(remoteTimer);remoteTimer=setTimeout(updateRemote,0);}
async function renderCameraResults(){startRemote();}
async function updateRemote(){
 if(currentTab!=='observe'||!me||document.hidden)return;
 const container=$('#camera-results');const active=cameras.filter(c=>c.active).slice(0,8),ids=new Set(active.map(c=>c.id));
 for(const [id,card] of remoteCards)if(!ids.has(id)){card.stop?.();card.root.remove();remoteCards.delete(id);}
 if(active.length)container.querySelector('.empty-cameras')?.remove();
 for(const c of active){
  if(remoteCards.has(c.id))continue;
  const root=document.createElement('div');root.className='remote-camera';root.dataset.cameraId=c.id;root.append(text('h3',c.name+' · '+(c.room||'Без места')));
  const stage=document.createElement('div');stage.className='stage';const img=document.createElement('img');img.alt='Поток камеры '+c.name;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('aria-label','Рамки телефона');
  const placeholder=text('div','Ожидаем телефон. Откройте ссылку и включите камеру.');placeholder.className='placeholder';stage.append(img,svg,placeholder);root.append(stage);
  const status=text('p','Ожидает подключения'),faces=document.createElement('div');const diagnostics=document.createElement('details');const summary=text('summary','Проверить качество камеры'),diagnosticBody=document.createElement('div');diagnosticBody.className='camera-diagnostics';diagnostics.append(summary,diagnosticBody);diagnostics.addEventListener('toggle',()=>{if(diagnostics.open)checkCamera(c.id,diagnosticBody);});root.append(status,faces,diagnostics);container.append(root);
  const card={root,img,svg,placeholder,status,faces,result:null,resultFrames:[],lastPaint:0};remoteCards.set(c.id,card);
  card.stop=watchPreview(c.id,(url,meta,stats)=>{
   card.img.src=url;card.placeholder.hidden=true;
   if(meta.result?.received_at){card.result=meta.result;const now=performance.now();card.resultFrames.push(now);card.resultFrames=card.resultFrames.filter(t=>now-t<5000);faceRows(card.faces,card.result.faces||[]);}
   const result=card.result;const fresh=result?.received_at&&Date.now()/1000-result.received_at<3;
   if(fresh)drawFaces(card.svg,card.img,result);else card.svg.replaceChildren();
   const times=card.resultFrames,aiFps=times.length>1?(times.length-1)*1000/(times.at(-1)-times[0]):0;
   window.aiCameraMonitorStats??={};window.aiCameraMonitorStats[c.id]={video_fps:stats.fps,recognition_fps:aiFps,relay_ms:stats.relay_ms,total_ms:result?.timing?.total_ms||0};
   if(performance.now()-card.lastPaint>500){card.lastPaint=performance.now();setText(card.status,`Видео ${stats.fps.toFixed(1)} FPS · AI ${aiFps.toFixed(1)} FPS · ${fresh?result.faces.length:0} лиц · детекция ${result?.timing?.detect_ms||0} мс · эмбеддинги ${result?.timing?.embedding_ms||0} мс`);}
  },()=>{card.placeholder.hidden=false;setText(card.placeholder,'Нет потока. Включите камеру на телефоне и проверьте кабель/сеть.');card.svg.replaceChildren();card.faces.replaceChildren();card.result=null;card.resultFrames=[];if(window.aiCameraMonitorStats)delete window.aiCameraMonitorStats[c.id];setText(card.status,'Не передаёт');},error=>{setText(card.status,error.message);});
 }
 if(!active.length&&!container.children.length){const empty=text('p','Нет камер. Откройте «Камеры» и создайте ссылку.');empty.className='empty-cameras';container.append(empty);}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearRemote();else if(currentTab==='observe')startRemote();});
$('#debug').addEventListener('change',()=>{$('#model-status').hidden=!$('#debug').checked;});
$('#camera-add-open').addEventListener('click',()=>$('#camera-add-dialog').showModal());
$('#camera-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{const data=Object.fromEntries(new FormData(e.target));const connection=data.connection;delete data.connection;data.group_id=data.group_id?Number(data.group_id):null;const result=await api('/api/cameras',{method:'POST',body:data});if(connection==='desktop'){device=await api('/api/camera/activate',{method:'POST',body:{code:result.activation_path.split('/').at(-1)}});localStorage.setItem(tokenKey(),JSON.stringify(device));$('#camera-add-dialog').close();await showTab('observe');document.querySelector('.local-camera').open=true;$('#observe-start').click();return;}const url=(connection==='usb'?location.origin:me.phone_base)+result.activation_path;$('#phone-link').href=url;$('#phone-link').textContent=url;$('#connection-link').hidden=false;await refresh();tell('Ссылка создана. Она действует 10 минут.');}catch(error){tell(error.message,true);}finally{b.disabled=false;}});
$('#copy-link').addEventListener('click',async()=>{try{await navigator.clipboard.writeText($('#phone-link').href);tell('Ссылка скопирована');}catch{tell('Выделите ссылку и скопируйте её вручную');}});
$('#group-form').addEventListener('submit',async e=>{e.preventDefault();await withButton(e.submitter,async()=>{try{await api('/api/groups',{method:'POST',body:Object.fromEntries(new FormData(e.target))});e.target.reset();await refresh();tell('Группа добавлена');}catch(error){tell(error.message,true);}});});
$('#observe-start').addEventListener('click',async()=>{const b=$('#observe-start');b.disabled=true;try{device=readDevice();if(!device){const camera=await api('/api/cameras',{method:'POST',body:{name:'Камера компьютера',room:'Локальный тест'}});device=await api('/api/camera/activate',{method:'POST',body:{code:camera.activation_path.split('/').at(-1)}});localStorage.setItem(tokenKey(),JSON.stringify(device));}const video=$('#observe-video');await openCamera(video,'user',$('#observe-device').value);await optimizeUsbCapture(video);await refreshObserveDevices();await bindLocalCamera(video,device);if($('#desktop-relay').checked)stopLocalPreview=previewLoop(video,device,error=>tell(error.message,true));$('#observe-placeholder').hidden=true;$('#observe-stop').disabled=false;stopObserve=recognitionLoop(video,device,result=>{lastResult=result;updateLocalResult(result);drawFaces($('#observe-boxes'),video,result);faceRows($('#observe-results'),result.faces);$('#observe-timing').textContent=`${result.faces.length} лиц · детекция ${result.timing.detect_ms} мс · эмбеддинги ${result.timing.embedding_ms} мс · ответ ${result.network_ms} мс`;},error=>{tell(error.message,true);if(error.status===401){localStorage.removeItem(tokenKey());stopObservation();}});tell('Камера включена');}catch(e){stopObservation();tell(e.message,true);}});
$('#observe-stop').addEventListener('click',stopObservation);window.addEventListener('resize',()=>drawFaces($('#observe-boxes'),$('#observe-video'),lastResult));
$('#model-migration-people').onclick=()=>showTab('people');
const form=$('#registration-form');function checkForm(){const missing=[];if(!form.elements.surname.value.trim())missing.push('фамилия');if(!form.elements.first_name.value.trim())missing.push('имя');if(!form.elements.consent.checked)missing.push('согласие');$('#register-start').disabled=!!missing.length;$('#registration-missing').textContent=missing.length?'Нужно: '+missing.join(', '):'Можно начать регистрацию';}form.addEventListener('input',checkForm);
async function beginReenrollment(p){
 await showTab('register',true);scanPerson=p;$('#registration-form-panel').hidden=true;$('#registration-done').hidden=true;$('#registration-scan').hidden=true;
 setText($('#page-title'),'Обновить биометрию');$('#page-description').textContent=p.name;$('#page-description').hidden=false;
 const version=scanVersion;
 try{const draft=await api('/api/persons/'+p.id+'/biometrics/start',{method:'POST'});if(version!==scanVersion){await api('/api/enroll/'+draft.enrollment_id,{method:'DELETE'}).catch(()=>{});return;}enrollment=draft.enrollment_id;sampleCount=0;await openCamera($('#register-video'),'user',$('#observe-device').value);if(version!==scanVersion||enrollment!==draft.enrollment_id){stopCamera($('#register-video'));return;}$('#registration-scan').hidden=false;$('#registration-scan').classList.add('active');runScan();tell('');}
 catch(error){if(version!==scanVersion)return;await cancelEnrollment();scanPerson=null;await showTab('people');tell(error.message,true);}
}

const steps=['Смотрите прямо в камеру','Поверните голову в любую сторону','Теперь поверните голову в другую сторону','Немного поднимите подбородок','Немного опустите подбородок'];
try{$('#scan-voice').checked=localStorage.getItem('ai-camera-scan-voice')!=='false';}catch{}
$('#scan-voice').addEventListener('change',()=>{try{localStorage.setItem('ai-camera-scan-voice',$('#scan-voice').checked);}catch{}window.speechSynthesis?.cancel();});
$('#scan-debug').addEventListener('change',()=>$('#sample-quality').hidden=!$('#scan-debug').checked);
function say(phrase,key=phrase){
 const now=performance.now();if(key===voiceState){if(voiceReminder||now-voiceChanged<5000)return;voiceReminder=true;}else{voiceState=key;voiceChanged=now;voiceReminder=false;}
 if(!$('#scan-voice').checked||!window.speechSynthesis)return;
 const voice=speechSynthesis.getVoices().find(v=>v.lang.toLowerCase().startsWith(language()));if(!voice)return;
 speechSynthesis.cancel();const utterance=new SpeechSynthesisUtterance(t(phrase));utterance.lang=locale();utterance.voice=voice;speechSynthesis.speak(utterance);
}
function progress(){const step=Math.min(4,Math.floor(sampleCount/2));setText($('#step-number'),`Шаг ${step+1} из 5`);setText($('#step-hint'),steps[step]);setText($('#sample-count'),`Собрано ${sampleCount} из 10 образцов`);say(steps[step],'step-'+step);}
function scanState(state,ratio=0){$('#scan-oval').dataset.state=state;$('#scan-ring').style.strokeDashoffset=String(100-100*Math.max(0,Math.min(1,ratio)));}
function runScan(){const version=++scanVersion;stepDeadline=performance.now()+30000;$('#scan-retry').hidden=true;voiceState='';progress();scanTick(version);}
async function scanTick(version){
 if(version!==scanVersion||!enrollment)return;const id=enrollment,started=performance.now();
 if(started>stepDeadline){scanState('problem');setText($('#scan-reason'),'Не получилось. Попробуйте ещё раз');$('#scan-retry').hidden=false;say('Не получилось. Попробуйте ещё раз','timeout');return;}
 try{
  const frame=await jpeg($('#register-video'));if(version!==scanVersion)return;
  scanController=new AbortController();const timeout=setTimeout(()=>scanController.abort(),12000);let result;
  try{result=await api('/api/enroll/'+id+'/sample',{method:'POST',body:frame,signal:scanController.signal});}finally{clearTimeout(timeout);}
  if(version!==scanVersion||enrollment!==id)return;
  const previousStep=Math.floor(sampleCount/2);sampleCount=result.samples;
  const q=result.quality;
  $('#sample-quality').textContent=q?`Поворот ${q.pose_proxy} · наклон ${q.pitch_proxy} (оценки landmarks) · лицо ${q.width_px} px · det ${q.det_score} · резкость ${q.blur} · свет ${q.brightness} · удержание ${result.hold_ms} мс · ответ ${Math.round(performance.now()-started)} мс`:result.reason;
  setText($('#scan-reason'),result.accepted?'Образец получен':result.reason);
  scanState(result.problem?'problem':result.accepted?'done':q?'almost':'search',(sampleCount%2)/2+(result.progress||0)/2);
  if(result.reason&&!result.reason.startsWith('Не двигайтесь'))say(result.reason,'problem-'+result.reason);
  if(result.complete){
   $('#register-cancel').disabled=true;setText($('#scan-reason'),'Сохраняем регистрацию…');
   const saved=await api('/api/enroll/'+id+'/finish',{method:'POST'});if(version!==scanVersion)return;
   enrollment=null;stopCamera($('#register-video'));$('#registration-scan').classList.remove('active');$('#registration-scan').hidden=true;$('#registration-done').hidden=false;
   $('#registration-summary').replaceChildren(text('strong',saved.name,false),document.createTextNode('. '),text('span',`Сохранено ${saved.samples} эмбеддингов`),document.createTextNode('. '),text('span','Данные будут удалены'),document.createTextNode(' '+date(saved.expires)+'.'));
   $('#duplicate-warning').replaceChildren(...(saved.warnings.length?[text('span','Есть похожие участники:'),text('span',' '+saved.warnings.map(w=>w.name+' ('+w.similarity.toFixed(3)+')').join(', '),false)]:[text('span','Похожих участников выше порога предупреждения не найдено.')]));
   setText($('#registration-done h2'),scanPerson?'Готово. Биометрия обновлена':'Готово. Участник зарегистрирован');setText($('#register-again'),scanPerson?'Вернуться к ученикам':'Зарегистрировать ещё');say('Готово','done');tell(scanPerson?'Биометрия обновлена':'Регистрация завершена');await refresh();return;
  }
  if(Math.floor(sampleCount/2)!==previousStep){stepDeadline=performance.now()+30000;progress();}else setText($('#sample-count'),`Собрано ${sampleCount} из 10 образцов`);
 }catch(e){
  if(version!==scanVersion)return;scanState('problem');setText($('#scan-reason'),e.name==='AbortError'?'Сервер отвечает долго, пробуем ещё раз':e.message);say($('#scan-reason').textContent);
  if(e.status===401||e.status===404||e.status===410||e.message.includes('другой человек')){await cancelEnrollment();tell(e.message,true);return;}
 }finally{$('#register-cancel').disabled=false;}
 if(version===scanVersion&&enrollment)scanTimer=setTimeout(()=>scanTick(version),Math.max(0,350-(performance.now()-started)));
}
form.addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{
 scanPerson=null;const payload=Object.fromEntries(new FormData(form));payload.person_id=payload.person_id?Number(payload.person_id):null;payload.consent=form.elements.consent.checked;payload.retention_years=Number(payload.retention_years);payload.group_id=payload.group_id?Number(payload.group_id):null;
 const draft=await api('/api/enroll/start',{method:'POST',body:payload});enrollment=draft.enrollment_id;sampleCount=0;
 await openCamera($('#register-video'),'user',$('#observe-device').value);$('#registration-form-panel').hidden=true;$('#registration-done').hidden=true;$('#registration-scan').hidden=false;$('#registration-scan').classList.add('active');runScan();tell('');
 }catch(error){await cancelEnrollment();tell(error.message,true);}finally{checkForm();}});
$('#scan-retry').addEventListener('click',async()=>{try{await api('/api/enroll/'+enrollment+'/retry',{method:'POST'});runScan();}catch(e){tell(e.message,true);}});
$('#register-cancel').addEventListener('click',async()=>{const updating=!!scanPerson;await cancelEnrollment();scanPerson=null;if(updating)await showTab('people');tell(updating?'Обновление отменено. Прежние образцы сохранены.':'Регистрация отменена. Образцы не записаны.');});
$('#register-again').addEventListener('click',()=>{if(scanPerson){scanPerson=null;showTab('people');return;}$('#registration-done').hidden=true;$('#registration-form-panel').hidden=false;form.reset();$('#reenroll-notice').hidden=true;checkForm();});
window.addEventListener('pagehide',()=>{clearRemote();scanVersion++;clearTimeout(scanTimer);scanController?.abort();window.speechSynthesis?.cancel();stopObservation();stopCamera($('#register-video'));});
signedIn().catch(e=>{if(e.status!==401)tell(e.message,true);});
let installPrompt;
const presenceLabels={manual_attended:'Присутствовал · вручную',manual_late:'Опоздал · вручную',manual_absent:'Отсутствовал · вручную',present:'Присутствует',short_away:'Сейчас не виден',excused:'Сейчас не виден',review:'Долго не виден',not_seen:'Не замечен',not_started:'Нет наблюдений',no_camera:'Нет данных',attended:'Был в кабинете'};
const timeOnly=value=>value?new Date(value*1000).toLocaleTimeString(locale(),{timeZone:'Asia/Qyzylorda',hour:'2-digit',minute:'2-digit'}):'—';
async function refreshAttendance(){
 if(!$('#attendance-group').value){$('#attendance-roster').replaceChildren();$('#recipient-stats').replaceChildren();$('#curator-statistics').replaceChildren();$('#curator-period').textContent='';statisticsGroup='';setText($('#lesson-status'),'Администратор пока не назначил вам группу.');return;}if(attendanceLoading)return;attendanceLoading=true;
 try{
 const query=new URLSearchParams({group_id:$('#attendance-group').value,day:$('#attendance-day').value});if($('#attendance-lesson').value)query.set('lesson_id',$('#attendance-lesson').value);
 const data=await api('/api/attendance?'+query);attendanceData=data;
 const lessonSelect=$('#attendance-lesson'),choice=lessonSelect.value;lessonSelect.replaceChildren(uiOption('Автоматически',''),...data.lessons.map(l=>new Option(l.title+' · '+timeOnly(l.started_at)+(l.ended_at?' · итог':''),l.id)));lessonSelect.value=choice;
 if(!$('#attendance-day').value)$('#attendance-day').value=data.day;
 const noAssignedCamera=!data.cameras.length;
 const statusMessage=noAssignedCamera?'К этой группе не привязана камера кабинета. Появления с других камер показаны отдельно.':data.lesson?.ended_at?'История за выбранный день.':data.camera_online?'Камера на связи · список обновляется автоматически':'Нет свежих данных камеры · отсутствие учеников не подтверждается';
 setText($('#lesson-status'),statusMessage);if(data.configuration_warning){const warning=text('span',data.configuration_warning);warning.className='attendance-configuration-warning';$('#lesson-status').append(warning);}
 const root=$('#attendance-roster');root.replaceChildren();const filter=$('#attendance-filter').value,search=$('#attendance-search').value.toLowerCase();
 for(const p of data.people.filter(p=>p.name.toLowerCase().includes(search)&&(filter==='all'||(filter==='present'?['present','manual_attended','manual_late'].includes(p.status):['short_away','review','not_seen','manual_absent'].includes(p.status))))){
  const row=document.createElement('tr');row.dataset.personId=p.id;
  const nameCell=text('td',''),nameWrap=document.createElement('div');nameWrap.className='student-name';const initials=text('span',p.name.trim().split(/\s+/).slice(0,2).map(part=>part[0]).join('').toUpperCase(),false);initials.className='student-avatar';nameWrap.append(initials,text('strong',p.name,false));nameCell.append(nameWrap);if(p.entrance_seen)nameCell.append(text('small','У входа: '+timeOnly(p.entrance_seen)));row.append(nameCell);
  const hasNewerObservation=Boolean(p.last_observed_at&&(!p.last_seen||p.last_observed_at>p.last_seen));
  const status=text('td','');status.className='presence-'+p.status;const pill=text('span',hasNewerObservation&&['not_started','not_seen','no_camera'].includes(p.status)?'Есть наблюдение':presenceLabels[p.status]||p.status);pill.className='presence-pill';status.append(pill);
  if(p.observation_elsewhere&&hasNewerObservation){const elsewhere=text('span','Замечен в другом кабинете');elsewhere.className='presence-pill observation-elsewhere';status.append(elsewhere);}
  if(p.summary==='late'){const late=text('small','Опоздал'+(p.late_minutes?' · '+p.late_minutes+' мин':''));late.className='other-group';status.append(late);}
  const lastSeen=text('td','');lastSeen.className='attendance-last-seen';
  if(hasNewerObservation){
   const observed=document.createElement('div');observed.className='attendance-observation';observed.dataset.elsewhere=String(Boolean(p.observation_elsewhere));observed.append(text('small','Последнее появление'),text('time',date(p.last_observed_at),false),text('small',p.last_observed_room?t('Кабинет: {room}',{room:p.last_observed_room}):t('Кабинет не указан'),false));lastSeen.append(observed);
   if(p.last_seen)lastSeen.append(text('small',t(data.lesson?.schedule_id?'На выбранной паре: {time}':'За выбранный день: {time}',{time:timeOnly(p.last_seen)}),false));
  }else lastSeen.append(text('span',timeOnly(p.last_seen),false));
  row.append(status,text('td',timeOnly(p.first_seen),false),lastSeen,text('td',p.away_since?p.absence_minutes+' мин':'—'));
  const cell=document.createElement('td');if(data.lesson){const button=text('button','Исправить');button.addEventListener('click',()=>openCorrection(p));cell.append(button);if(p.correction&&p.correction.status!=='auto')cell.append(text('small',({attended:'Присутствовал',late:'Опоздал',absent:'Отсутствовал',excused:'Уважительная причина'}[p.correction.status])+' · '+p.correction.actor+' · '+p.correction.reason));}cell.append(text('small',({manual:'Отметка куратора',camera:'Подтверждено камерой',insufficient:'Данных недостаточно'}[p.source]||'Данных недостаточно')+' · данных камеры '+(p.camera_coverage_minutes||0)+' мин'));row.append(cell);root.append(row);
 }
 if(!root.children.length){const row=document.createElement('tr'),cell=text('td',data.people.length?'Нет учеников по выбранному фильтру.':'В группе пока нет зарегистрированных учеников.');cell.colSpan=6;row.append(cell);root.append(row);}
 $('#attendance-cameras').replaceChildren(...data.cameras.map(c=>{const badge=text('span',c.name+' · '+({online:'Работает',offline:'Нет связи',poor_view:'Плохой обзор'}[c.status]));badge.className='badge';return badge;}));$('#attendance-summary').textContent=data.lesson?.ended_at?'Итог: были '+data.summary.attended+' · опоздали '+data.summary.late+' · не подтверждены '+data.summary.unconfirmed+' · отсутствовали (вручную) '+data.summary.absent:(data.lesson?.schedule_id?'С начала пары: присутствие подтверждено '+(data.summary.attended+data.summary.late)+' · опоздали '+data.summary.late:'Расписание не задано: показано присутствие за день. Опоздания без времени начала пары не определяются.')+' · короткие отлучки без уведомлений.';
 if(!data.cameras.length)$('#attendance-cameras').append(text('span','Камера кабинета не назначена'));if($('#attendance-history').parentElement.open)await correctionHistory();
 const stats=$('#recipient-stats');stats.replaceChildren();for(const [label,value] of [['Всего',data.people.length],['В кабинете',data.people.filter(p=>p.status==='present').length],['Не видны',data.people.filter(p=>['short_away','excused','review'].includes(p.status)).length],['Опоздали',data.summary.late]]){const metric=document.createElement('div');metric.className='curator-metric';metric.dataset.kind=label==='В кабинете'?'present':label==='Опоздали'?'late':label==='Не видны'?'away':'total';metric.append(text('strong',value),text('span',label));stats.append(metric);}
 await refreshCuratorStatistics();
 }finally{attendanceLoading=false;}
}
for(const id of ['attendance-group','attendance-day','attendance-lesson','attendance-filter'])$('#'+id).addEventListener('change',()=>{if(['attendance-group','attendance-day'].includes(id))$('#attendance-lesson').value='';refreshAttendance().catch(e=>tell(e.message,true));});
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;$('#install-app').hidden=false;});
$('#install-app').addEventListener('click',async()=>{if(!installPrompt)return;await installPrompt.prompt();await installPrompt.userChoice;installPrompt=null;$('#install-app').hidden=true;});
window.addEventListener('appinstalled',()=>{$('#install-app').hidden=true;installPrompt=null;});

const weekdays=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];let editingSchedule=null;
const clock=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
async function renderSchedule(){const plans=await api('/api/schedules'),root=$('#schedule-list');await renderExceptions();if(!paintAllowed('schedules',plans,root))return;const selector=$('#exception-plan'),chosen=selector.value;selector.replaceChildren(...plans.map(p=>new Option(p.group_name+' · '+weekdays[p.weekday]+' · '+p.title,p.id)));selector.value=chosen&&plans.some(p=>String(p.id)===chosen)?chosen:(plans[0]?.id||'');root.replaceChildren();for(const p of plans){const row=document.createElement('div');row.className='schedule-row';const content=document.createElement('div');content.append(text('strong',weekdays[p.weekday]+' '+clock(p.start_minute)+'–'+clock(p.end_minute)+' · '+p.title),text('p',p.group_name+' · кабинет '+p.room));const edit=text('button','Изменить');edit.onclick=()=>{editingSchedule=p.id;const f=$('#schedule-form');for(const key of ['group_id','weekday','title','room'])f.elements[key].value=p[key];f.elements.start.value=clock(p.start_minute);f.elements.end.value=clock(p.end_minute);$('#schedule-form-title').textContent='Изменить пару';$('#schedule-cancel').hidden=false;};const remove=text('button','Удалить');remove.onclick=async()=>{if(!await confirmAction('Удалить эту пару из расписания? История сохранится.'))return;try{await api('/api/schedules/'+p.id,{method:'DELETE'});await renderSchedule();tell('Пара удалена');}catch(e){tell(e.message,true);}};const transfer=text('button','Перенести кабинет');transfer.onclick=()=>{const f=$('#exception-form');f.reset();f.elements.schedule_id.value=p.id;f.elements.day.value=new Date(Date.now()+5*3600*1000).toISOString().slice(0,10);f.elements.room.focus();f.scrollIntoView({behavior:'smooth'});tell('Укажите новый кабинет, дату и причину. Время пары сохранится.');};row.append(content,edit,transfer,remove);root.append(row);}if(!plans.length)root.append(text('p','Расписания пока нет. Работает учёт присутствия за день.'));}
function resetSchedule(){$('#schedule-form').reset();editingSchedule=null;$('#schedule-form-title').textContent='Добавить пару';$('#schedule-cancel').hidden=true;}
$('#schedule-cancel').onclick=resetSchedule;
$('#schedule-form').onsubmit=async e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.target));data.group_id=Number(data.group_id);data.weekday=Number(data.weekday);if(!data.group_id){tell('Выберите группу',true);return;}try{await api('/api/schedules'+(editingSchedule?'/'+editingSchedule:''),{method:editingSchedule?'PUT':'POST',body:data});resetSchedule();await renderSchedule();tell('Расписание сохранено');}catch(err){tell(err.message,true);}};
$('#attendance-search').oninput=()=>refreshAttendance().catch(e=>tell(e.message,true));
function openCorrection(person){const lid=attendanceData?.lesson?.id;if(!lid)return;const dialog=document.createElement('dialog');dialog.className='correction-dialog';const form=document.createElement('form');form.append(text('h2','Отметка: '+person.name),text('p',attendanceData.lesson.title+' · '+timeOnly(attendanceData.lesson.started_at)));const label=text('label','Результат'),select=document.createElement('select');select.append(uiOption('Присутствовал','attended'),uiOption('Опоздал','late'),uiOption('Отсутствовал','absent'),uiOption('Пропуск по уважительной причине','excused'),uiOption('Вернуть автоматическую отметку','auto'));label.append(select);const reasonLabel=text('label','Причина исправления'),reason=document.createElement('textarea');reason.required=true;reason.minLength=3;reason.maxLength=300;reasonLabel.append(reason);const save=text('button','Сохранить отметку');save.className='primary';const cancel=text('button','Отмена');cancel.type='button';cancel.onclick=()=>dialog.close();form.append(label,reasonLabel,text('p','Ручная отметка изменяет итог пары. Она не доказывает, что ученик сейчас перед камерой.'),save,cancel);form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{await api('/api/lessons/'+lid+'/persons/'+person.id+'/correction',{method:'POST',body:{status:select.value,reason:reason.value}});dialog.close();statisticsAt=0;await refreshAttendance();await correctionHistory();tell('Отметка сохранена в истории');}catch(err){tell(err.message,true);}finally{save.disabled=false;}};dialog.onclose=()=>dialog.remove();dialog.append(form);document.body.append(dialog);dialog.showModal();}
async function correctionHistory(){const root=$('#attendance-history');root.replaceChildren();if(!attendanceData?.lesson)return;const rows=await api('/api/lessons/'+attendanceData.lesson.id+'/corrections');for(const row of rows)root.append(text('p',row.name+' · '+({attended:'присутствовал',late:'опоздал',absent:'отсутствовал',excused:'уважительная причина',auto:'автоматически'}[row.status])+' · '+row.actor+' · '+date(row.created_at)+' · '+row.reason));if(!rows.length)root.append(text('p','Исправлений нет.'));}
$('#attendance-history').parentElement.addEventListener('toggle',e=>{if(e.target.open)correctionHistory().catch(err=>tell(err.message,true));});

function clearReport(){$('#report-people').replaceChildren();$('#report-details').replaceChildren();$('#report-status').textContent='Выберите период и нажмите «Показать отчёт».';}
function reportGroups(items){const select=$('#report-group'),value=select.value;if(!paintAllowed('report-groups',items,select))return;select.replaceChildren(...items.map(g=>new Option(g.name,g.id)));select.value=items.some(g=>String(g.id)===value)?value:(items[0]?.id||'');if(value!==select.value)clearReport();}
const reportLabels={attended:'Был замечен',late:'Опоздал',unconfirmed:'Не подтверждено',absent:'Отсутствовал (вручную)',excused:'Уважительная причина'};
function reportDates(){if($('#report-period').value==='custom')return;const today=new Date(Date.now()+5*3600*1000);const end=today.toISOString().slice(0,10);today.setUTCDate(today.getUTCDate()-Number($('#report-period').value)+1);$('#report-start').value=today.toISOString().slice(0,10);$('#report-end').value=end;}
reportDates();$('#report-period').onchange=()=>{reportDates();clearReport();};$('#report-group').onchange=()=>{clearReport();if(me?.role==='teacher'&&$('#attendance-group').value!==$('#report-group').value){$('#attendance-group').value=$('#report-group').value;$('#attendance-group').dispatchEvent(new Event('change'));}};
for(const id of ['report-start','report-end'])$('#'+id).onchange=()=>{$('#report-period').value='custom';clearReport();};
$('#curator-report-open').onclick=()=>curatorWorkspace.show('reports');
function reportQuery(){if(!$('#report-group').value)throw new Error('Выберите назначенную группу');if(!$('#report-start').value||!$('#report-end').value)throw new Error('Выберите даты');return new URLSearchParams({group_id:$('#report-group').value,start:$('#report-start').value,end:$('#report-end').value});}
$('#report-form').onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{const data=await api('/api/attendance/report?'+reportQuery());$('#report-status').textContent=data.group+' · '+data.lessons+' завершённых пар / дней. '+data.note;const root=$('#report-people');root.replaceChildren();for(const p of data.people){const row=document.createElement('tr');for(const v of [p.name,p.lessons,p.attended,p.late,p.unconfirmed,p.absent,p.excused||0])row.append(text('td',v));root.append(row);}if(!data.people.length){const row=document.createElement('tr'),cell=text('td','В группе нет действующих зарегистрированных учеников.');cell.colSpan=6;row.append(cell);root.append(row);}const details=$('#report-details');details.replaceChildren();for(const r of data.rows)details.append(text('p',date(r.started_at)+' · '+r.title+' · '+(r.room||'Без кабинета')+' · '+r.name+' · '+reportLabels[r.summary]+(r.correction?' · '+r.correction.actor+': '+r.correction.reason:'')));if(!data.rows.length)details.append(text('p','В выбранном периоде нет завершённых пар с данными.'));}catch(err){$('#report-status').textContent=err.message;$('#report-people').replaceChildren();$('#report-details').replaceChildren();tell(err.message,true);}finally{button.disabled=false;}};
$('#report-export').onclick=async()=>{const button=$('#report-export');button.disabled=true;try{const response=await fetch('/api/attendance/report.xlsx?'+reportQuery(),{credentials:'include'});if(!response.ok){const data=await response.json();throw new Error(typeof data.detail==='string'?data.detail:'Не удалось выгрузить отчёт');}const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download='Посещаемость.xlsx';link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);tell('Excel сформирован');}catch(err){tell(err.message,true);}finally{button.disabled=false;}};
async function checkCamera(cid,root){try{const d=await api('/api/cameras/'+cid+'/diagnostics');root.replaceChildren(text('strong',({offline:'Нет свежих кадров — проверьте телефон и подключение',no_faces:'Лиц не видно — направьте камеру на человека для проверки',attention:'Есть замечания к качеству',good:'Качество подходит'}[d.status])));for(const f of d.faces){root.append(text('p','Трек '+f.track_id+' · лицо '+f.width_px+' px · свет '+f.brightness+' · резкость '+f.blur+' · det '+f.det_score),text('p',f.reason));for(const hint of f.hints)root.append(text('p',hint));}root.append(text('small','60+ px — ориентир, не гарантия узнавания. Минимум: '+d.thresholds.minimum_face_px+' px · свет '+d.thresholds.brightness+' · резкость '+d.thresholds.blur+' · det '+d.thresholds.det_score));const retry=text('button','Проверить снова');retry.onclick=()=>checkCamera(cid,root);root.append(retry);}catch(err){root.replaceChildren(text('p',err.message));}}

async function renderExceptions(){const root=$('#exception-list'),rows=await api('/api/schedule-exceptions');if(!paintAllowed('schedule-exceptions',rows,root))return;root.replaceChildren();for(const e of rows){const row=document.createElement('div');row.className='schedule-row';row.append(text('p',e.day+' · '+e.group_name+' · '+e.original_title+' · '+(e.cancelled?'Отменено':(e.room+' '+clock(e.start_minute)+'–'+clock(e.end_minute)))+' · '+e.reason));const remove=text('button','Убрать исключение');remove.onclick=async()=>{if(!await confirmAction('Вернуть обычное расписание на эту дату?',{danger:false,title:'Вернуть расписание',confirmLabel:'Вернуть'}))return;try{await api('/api/schedule-exceptions/'+e.id,{method:'DELETE'});await renderExceptions();}catch(err){tell(err.message,true);}};row.append(remove);root.append(row);}if(!rows.length)root.append(text('p','Исключений пока нет.'));}
$('#exception-form').onsubmit=async e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.target));data.schedule_id=Number(data.schedule_id);data.cancelled=e.target.elements.cancelled.checked;for(const key of ['title','room','start','end'])if(!data[key])delete data[key];try{await api('/api/schedule-exceptions',{method:'POST',body:data});await renderExceptions();tell('Изменение на дату сохранено');}catch(err){tell(err.message,true);}};

async function refreshObserveDevices(){
 const select=$('#observe-device'), selected=select.value;
 const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput');
 select.replaceChildren(uiOption('Автоматический выбор',''));
 devices.forEach((d,i)=>select.add(new Option(d.label||`Камера ${i+1}`,d.deviceId)));
 select.value=selected;
 if(!selected){const active=$('#observe-video').srcObject?.getVideoTracks()[0];select.value=active?.getSettings().deviceId||'';}
}
$('#observe-device').addEventListener('change',()=>{if($('#observe-video').srcObject){stopObservation();$('#observe-start').click();}});

function applyTheme(theme){
 document.documentElement.dataset.theme=theme;
 const button=$('#theme-toggle');setText(button,theme==='dark'?'Светлая тема':'Тёмная тема');button.setAttribute('aria-pressed',String(theme==='dark'));
 document.querySelector('meta[name="theme-color"]').content=theme==='dark'?'#111923':'#f3f6f9';
}
let savedTheme;try{savedTheme=localStorage.getItem('ai-camera-theme');}catch{}
applyTheme(savedTheme||'dark');
$('#theme-toggle').addEventListener('click',()=>{const theme=document.documentElement.dataset.theme==='dark'?'light':'dark';applyTheme(theme);try{localStorage.setItem('ai-camera-theme',theme);}catch{}});
onLanguageChange(()=>{paintCache.clear();noticeSnapshot='';applyTheme(document.documentElement.dataset.theme||'dark');voiceState='';window.speechSynthesis?.cancel();if(!$('#registration-scan').hidden)progress();if(me)refresh().catch(e=>tell(e.message,true));});
function updateLocalResult(result){
 const card=remoteCards.get(device?.camera_id);if(!card?.directVideo)return;
 const now=performance.now();localAiTimes.push(now);localAiTimes=localAiTimes.filter(t=>now-t<5000);
 card.result=result;drawFaces(card.svg,card.directVideo,result);faceRows(card.faces,result.faces||[]);
}
async function bindLocalCamera(source,dev){
 await refresh();await updateRemote();const card=remoteCards.get(dev.camera_id);if(!card)return;
 card.stop?.();card.stop=null;card.img.hidden=true;card.placeholder.hidden=true;
 const video=document.createElement('video');video.autoplay=true;video.muted=true;video.playsInline=true;video.setAttribute('aria-label','Прямой USB-поток');
 card.img.before(video);video.srcObject=source.srcObject;await video.play();card.directVideo=video;source.parentElement.hidden=true;
 localAiTimes=[];localVideoFps=0;let stopped=false,handle,lastStatus=0,frames=[];
 function frame(now){
  if(stopped)return;frames.push(now);frames=frames.filter(t=>now-t<2000);
  localVideoFps=frames.length>1?(frames.length-1)*1000/(frames.at(-1)-frames[0]):0;
  if(now-lastStatus>500){lastStatus=now;const t=localAiTimes,r=card.result,ai=t.length>1?(t.length-1)*1000/(t.at(-1)-t[0]):0;
   setText(card.status,`USB видео ${localVideoFps.toFixed(1)} FPS · AI ${ai.toFixed(1)} FPS · ${r?.faces?.length||0} лиц · детекция ${r?.timing?.detect_ms||0} мс · эмбеддинги ${r?.timing?.embedding_ms||0} мс`);
  }
  handle=video.requestVideoFrameCallback?video.requestVideoFrameCallback(frame):requestAnimationFrame(frame);
 }
 handle=video.requestVideoFrameCallback?video.requestVideoFrameCallback(frame):requestAnimationFrame(frame);
 stopLocalDirect=()=>{stopped=true;if(video.cancelVideoFrameCallback)video.cancelVideoFrameCallback(handle);else cancelAnimationFrame(handle);source.parentElement.hidden=false;video.srcObject=null;video.remove();card.directVideo=null;card.root.remove();remoteCards.delete(dev.camera_id);startRemote();};
}

async function optimizeUsbCapture(video){
 const track=video.srcObject.getVideoTracks()[0],caps=track.getCapabilities?.()||{};
 const maxFps=Math.min(60,caps.frameRate?.max||30),width=Math.min(1280,caps.width?.max||1280),height=Math.min(720,caps.height?.max||720);
 try{await track.applyConstraints({width:{ideal:width},height:{ideal:height},frameRate:{min:Math.min(24,maxFps),ideal:maxFps,max:maxFps}});}catch{await track.applyConstraints({frameRate:{ideal:maxFps},width:{ideal:width},height:{ideal:height}}).catch(()=>{});}
 const actual=track.getSettings();
 $('#capture-info').textContent=`${track.label} · источник ${actual.width}×${actual.height} · режим ${actual.frameRate?.toFixed(1)||'?'} FPS · максимум камеры ${caps.width?.max||'?'}×${caps.height?.max||'?'} / ${caps.frameRate?.max||'?'} FPS. При слабом свете камера может снижать FPS из-за длинной выдержки.`;
}
$('#desktop-relay').addEventListener('change',()=>{stopLocalPreview?.();stopLocalPreview=null;if($('#desktop-relay').checked&&$('#observe-video').srcObject)stopLocalPreview=previewLoop($('#observe-video'),device,error=>tell(error.message,true));});

let statisticsAt=0,statisticsGroup='';
async function refreshCuratorStatistics(){
 const gid=$('#attendance-group').value;if(!gid||me?.role==='admin')return;
 if(statisticsGroup===gid&&performance.now()-statisticsAt<30000)return;
 const data=await api('/api/attendance/statistics?group_id='+encodeURIComponent(gid));statisticsAt=performance.now();statisticsGroup=gid;
 $('#curator-period').textContent='Последние '+data.period_days+' дней · завершённые пары. Неподтверждённое присутствие не означает прогул.';
 const root=$('#curator-statistics');root.replaceChildren();for(const p of data.people){const row=document.createElement('tr');for(const value of [p.name,p.lessons,p.late,p.late_minutes,p.absent,p.unconfirmed,p.no_data||0])row.append(text('td',value));root.append(row);}
}
function renderCuratorNotices(data){
 noticeData=data;const snapshot=JSON.stringify([data.notifications,noticeFilter]);if(snapshot===noticeSnapshot)return;noticeSnapshot=snapshot;const root=$('#recipient-notifications');root.replaceChildren();
 const notices=[...data.notifications].filter(n=>noticeFilter==='all'||(!['arrived','sighting'].includes(n.kind)&&!n.read_at&&!n.resolved_at)).sort((a,b)=>Number(!!a.resolved_at||!!a.read_at)-Number(!!b.resolved_at||!!b.read_at)||b.observed_at-a.observed_at);
 $('#notice-count').textContent=data.unread?data.unread+' новых':'';$('#notice-badge').hidden=me?.role!=='teacher';$('#notice-badge').textContent='Уведомления'+(data.unread?' · '+data.unread:'');
 for(const n of notices){
  const design=noticeDesign(n),row=document.createElement('article');row.className='curator-notice'+(!n.read_at&&!n.resolved_at?' unread':'');row.dataset.tone=design.tone;
  const symbol=text('span','');symbol.className='notice-symbol';symbol.append(noticeIcon(design.icon));
  const content=document.createElement('div');content.className='notice-content';const heading=document.createElement('div');heading.className='notice-row-heading';heading.append(text('strong',design.title),text('time',timeOnly(n.observed_at)));
  content.append(heading);if(n.source!=='admin')content.append(text('div',n.name+(n.group_name?' · '+n.group_name:'')));
  const body=text('p',design.body);content.append(body);
  const meta=text('small',new Date(n.observed_at*1000).toLocaleDateString(locale(),{timeZone:'Asia/Qyzylorda'})+(n.source==='admin'?(n.kind==='wrong_room'?' · Камера':' · Администратор'):' · '+n.lesson_title+(n.room?' · Кабинет '+n.room:'')));meta.className='notice-meta';content.append(meta);
  const actions=document.createElement('div');actions.className='notice-row-actions';
  if(design.body.length>170){const more=text('button','Подробнее');more.type='button';more.setAttribute('aria-expanded','false');more.onclick=()=>{const expanded=row.classList.toggle('expanded');setText(more,expanded?'Свернуть':'Подробнее');more.setAttribute('aria-expanded',String(expanded));};actions.append(more);}
  if(n.resolved_at)actions.append(text('span','Ситуация закрыта'));else if(!n.read_at){const read=text('button','Прочитано');read.type='button';read.onclick=async()=>{read.disabled=true;try{await api(n.source==='event'?'/api/notifications/'+n.id+'/read':n.source==='admin'?'/api/curator/messages/'+n.id+'/read':'/api/attendance/notifications/'+n.id+'/read',{method:'POST'});await refreshPortal();}catch(e){tell(e.message,true);read.disabled=false;}};actions.append(read);}else actions.append(text('span','Прочитано'));
  const remove=text('button','Удалить');remove.type='button';remove.className='notice-delete';remove.setAttribute('aria-label','Удалить уведомление: '+design.title);remove.onclick=()=>dismissNotice(n,remove);actions.append(remove);content.append(actions);row.append(symbol,content);attachNoticeSwipe(row,()=>dismissNotice(n,remove));root.append(row);
 }
 if(!notices.length){const empty=document.createElement('div');empty.className='notice-empty';empty.append(noticeIcon('check'),text('strong','Всё спокойно'),text('p',noticeFilter==='all'?'Новые сообщения появятся здесь автоматически.':'Сейчас нет сообщений, требующих внимания.'));root.append(empty);}
}
for(const [id,value] of [['notice-all','all'],['notice-important','important']])$('#'+id).onclick=()=>{noticeFilter=value;$('#notice-all').setAttribute('aria-pressed',String(value==='all'));$('#notice-important').setAttribute('aria-pressed',String(value==='important'));if(noticeData)renderCuratorNotices(noticeData);};
function openNoticePanel(){inAppNotice.hide();if(me?.role==='parent'){const notices=$('#parent-notices');notices.open=true;notices.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});return;}if(me?.role==='teacher')curatorWorkspace.show('notifications');}
$('#notice-badge').onclick=openNoticePanel;$('#notice-panel-close').onclick=()=>{if(me?.role==='teacher')curatorWorkspace.show('attendance');else $('#notice-panel').close();};
$('#notice-panel').addEventListener('click',e=>{if(e.target===$('#notice-panel')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
async function dismissNotice(n,button){button.disabled=true;try{await api('/api/curator/notifications/'+(n.source||'attendance')+'/'+n.id,{method:'DELETE'});noticeSnapshot='';await refreshPortal();}catch(error){button.disabled=false;tell(error.message,true);}}
$('#notice-clear').onclick=async()=>{const button=$('#notice-clear');button.disabled=true;try{await api('/api/curator/notifications',{method:'DELETE'});noticeSnapshot='';await refreshPortal();}catch(error){tell(error.message,true);}finally{button.disabled=false;}};
async function loadAlertPolicy(){if(currentTab!=='cameras'||me?.role!=='admin')return;const f=$('#alert-policy-form');if(f.contains(document.activeElement)||f.dataset.dirty==='true')return;const p=await api('/api/attendance/policy');for(const [k,v] of Object.entries(p))if(f.elements[k])f.elements[k].value=v;}
$('#alert-policy-form').onsubmit=async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{const data=Object.fromEntries([...new FormData(e.target)].map(([k,v])=>[k,Number(v)]));await api('/api/attendance/policy',{method:'PUT',body:data});delete e.target.dataset.dirty;$('#alert-policy-status').textContent='Правила сохранены.';}catch(err){$('#alert-policy-status').textContent=err.message;}finally{b.disabled=false;}};

async function openPersonDetails(person){
 const data=await api('/api/persons/'+person.id+'/details');
 const previousFocus=document.activeElement,dialog=document.createElement('dialog');dialog.className='correction-dialog person-details admin-person-dialog';
 const form=document.createElement('form');form.className='person-details-form';
 const header=document.createElement('header');header.className='person-details-header';
 const eyebrow=text('span','АНКЕТА УЧЕНИКА');eyebrow.className='eyebrow';const title=text('h2','Редактировать ученика');title.id='person-details-title-'+person.id;const description=text('p','Данные доступны только администратору. Изменения не требуют нового скана лица.');description.id=title.id+'-description';header.append(eyebrow,title,description);dialog.setAttribute('aria-labelledby',title.id);dialog.setAttribute('aria-describedby',description.id);
 const body=document.createElement('div');body.className='person-details-body';
 const mainSection=document.createElement('fieldset');mainSection.className='person-details-section';mainSection.append(text('legend','Основные данные'));const mainGrid=document.createElement('div');mainGrid.className='person-details-grid';mainSection.append(mainGrid);
 const contactSection=document.createElement('fieldset');contactSection.className='person-details-section';contactSection.append(text('legend','Контакты'));const contactGrid=document.createElement('div');contactGrid.className='person-details-grid';contactSection.append(contactGrid);
 const nameLabel=text('label','ФИО'),nameInput=document.createElement('input');nameLabel.className='person-field-wide';nameInput.name='name';nameInput.required=true;nameInput.maxLength=242;nameInput.value=data.name;nameLabel.append(nameInput);mainGrid.append(nameLabel);
 const groupLabel=text('label','Группа ученика'),groupSelect=document.createElement('select');groupSelect.name='group_id';groupSelect.setAttribute('aria-label','Группа ученика');groupSelect.append(uiOption('Без группы',''),...groups.map(g=>new Option(g.name,g.id)));groupSelect.value=data.group_id||'';groupLabel.append(groupSelect);mainGrid.append(groupLabel);
 for(const [key,label,type] of [['student_phone','Телефон студента','tel'],['parent_phone','Телефон одного родителя','tel'],['home_address','Домашний адрес','textarea'],['tax_id','ИИН / ИНН','text']]){
  const row=text('label',label),input=document.createElement(type==='textarea'?'textarea':'input');input.name=key;input.value=data[key]||'';input.autocomplete='off';
  if(type!=='textarea')input.type=type;input.maxLength=key==='home_address'?300:key==='tax_id'?12:40;
  if(key==='tax_id'){input.inputMode='numeric';input.pattern='[0-9]{10}|[0-9]{12}';}if(key==='home_address'){row.className='person-field-wide';input.rows=2;}row.append(input);(key==='tax_id'?mainGrid:contactGrid).append(row);
 }
 const retention=text('p','Дата удаления данных: '+date(data.expires)+'. Срок хранения и образцы лица сохраняются.');retention.className='person-details-retention';const bioNote=text('p','Обновление биометрии запускает новый скан. Несохранённые правки анкеты не применяются.');bioNote.className='person-details-bio-note';body.append(mainSection,contactSection,retention,bioNote);
 const footer=document.createElement('footer');footer.className='person-details-footer';const actions=document.createElement('div');actions.className='person-details-actions';
 const status=text('p','');status.className='person-details-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');const save=text('button','Сохранить анкету');save.type='submit';save.className='primary';const close=text('button','Закрыть');close.type='button';close.onclick=()=>dialog.close();
 const biometrics=text('button','Обновить биометрию');biometrics.className='person-biometrics-button';biometrics.type='button';biometrics.onclick=async()=>{biometrics.disabled=true;try{const fresh=await api('/api/persons/'+person.id+'/details');dialog.close();await beginReenrollment({...person,...fresh,group_name:groups.find(g=>g.id===fresh.group_id)?.name||''});}catch(err){status.dataset.state='error';setText(status,err.message);}finally{biometrics.disabled=false;}};
 actions.append(biometrics,close,save);footer.append(status,actions);form.append(header,body,footer);form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{const payload=Object.fromEntries(new FormData(form));payload.group_id=payload.group_id?Number(payload.group_id):null;await api('/api/persons/'+person.id+'/details',{method:'PATCH',body:payload});status.dataset.state='success';setText(status,'Анкета сохранена.');await refresh();}catch(err){status.dataset.state='error';setText(status,err.message);}finally{save.disabled=false;}};
 dialog.append(form);dialog.onclose=()=>{dialog.remove();if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true});};document.body.append(dialog);dialog.showModal();
}
