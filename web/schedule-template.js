import {t,onLanguageChange} from './i18n.js';

// Presets are editable starting points, not a claim about the college timetable.
const SHIFTS={morning:{start:'08:00',count:3},afternoon:{start:'13:00',count:3},evening:{start:'18:00',count:3}};
const clock=minutes=>String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0');
function label(node,source,params){node.dataset.i18n=source;node.textContent=t(source,params);if(params)delete node.dataset.i18n;}

export function initScheduleTemplate({api,onSaved}){
 const form=document.querySelector('#shift-form'),root=document.querySelector('#shift-preview'),status=document.querySelector('#shift-status'),submit=document.querySelector('#shift-save');
 const days=new Set([0,1,2,3,4]);let groupSignature='',busy=false,lastStatus={source:'',params:undefined};
 function message(source,params){lastStatus={source,params};label(status,source,params);}
 const fields=form.elements;
 function state(){
  const [hour,minute]=(fields.start.value||'').split(':').map(Number),count=Number(fields.lessons_count.value),length=Number(fields.lesson_minutes.value),pause=Number(fields.break_minutes.value);
  if(!fields.start.value||!Number.isInteger(hour)||!Number.isInteger(minute)||!Number.isInteger(count)||count<1||count>8||!Number.isInteger(length)||length<15||length>180||!Number.isInteger(pause)||pause<0||pause>60)return {reason:'Проверьте время и длительность пар.'};
  const begin=hour*60+minute,end=begin+count*length+(count-1)*pause;
  if(end>=1440)return {reason:'Смена должна закончиться до полуночи. Уменьшите число пар или их длительность.'};
  return {begin,end,count,length,pause};
 }
 function render(){
  const values=state();root.replaceChildren();
  for(const button of form.querySelectorAll('[data-shift]')){
   const preset=SHIFTS[button.dataset.shift];button.setAttribute('aria-pressed',String(fields.start.value===preset.start&&values.count===preset.count&&values.length===90&&values.pause===10));
  }
  for(const button of form.querySelectorAll('[data-weekday]'))button.setAttribute('aria-pressed',String(days.has(Number(button.dataset.weekday))));
  if(values.reason){const item=document.createElement('li');label(item,values.reason);root.append(item);}
  else for(let i=0;i<values.count;i++){
   const row=document.createElement('li'),time=document.createElement('time'),title=document.createElement('strong');row.className='shift-preview-lesson';
   time.textContent=clock(values.begin+i*(values.length+values.pause))+' — '+clock(values.begin+i*(values.length+values.pause)+values.length);
   label(title,'Пара {number}',{number:i+1});row.append(title,time);root.append(row);
   if(i<values.count-1&&values.pause){const pause=document.createElement('li');pause.className='shift-preview-break';label(pause,'Перемена · {minutes} мин',{minutes:values.pause});root.append(pause);}
  }
  let reason=values.reason||(!days.size?'Выберите хотя бы один день.':!fields.group_id.value||!fields.room.value.trim()?'Выберите группу и кабинет.':'');
  submit.disabled=busy||!!reason;
  label(document.querySelector('#shift-missing'),reason);
 }
 function changed(){message('');status.removeAttribute('data-tone');render();}
 form.addEventListener('input',changed);form.addEventListener('change',changed);
 form.querySelectorAll('[data-shift]').forEach(button=>button.onclick=()=>{
  const preset=SHIFTS[button.dataset.shift];fields.start.value=preset.start;fields.lessons_count.value=preset.count;fields.lesson_minutes.value=90;fields.break_minutes.value=10;changed();
 });
 form.querySelectorAll('[data-weekday]').forEach(button=>button.onclick=()=>{const day=Number(button.dataset.weekday);days.has(day)?days.delete(day):days.add(day);changed();});
 document.querySelector('#shift-today').onclick=()=>{days.clear();days.add((new Date(Date.now()+5*3600000).getUTCDay()+6)%7);changed();};
 form.onsubmit=async event=>{
  event.preventDefault();if(busy||!form.reportValidity())return;render();if(submit.disabled)return;
  busy=true;submit.disabled=true;submit.setAttribute('aria-busy','true');message('Сохраняем расписание…');
  const payload={group_id:Number(fields.group_id.value),room:fields.room.value.trim(),weekdays:[...days].sort(),start:fields.start.value,lessons_count:Number(fields.lessons_count.value),lesson_minutes:Number(fields.lesson_minutes.value),break_minutes:Number(fields.break_minutes.value)};
  try{
   const result=await api('/api/schedules/template',{method:'POST',body:payload});
   status.dataset.tone='success';message('Добавлено пар: {created}. Уже были в расписании: {skipped}.',{created:result.created,skipped:result.skipped});
   await onSaved();
  }catch(error){status.dataset.tone='error';message(error.message);}
  finally{busy=false;submit.removeAttribute('aria-busy');render();}
 };
 onLanguageChange(()=>{render();label(status,lastStatus.source,lastStatus.params);});render();
 return {
  updateGroups(groups){
   const signature=JSON.stringify(groups);if(signature===groupSignature)return;groupSignature=signature;
   const value=fields.group_id.value,placeholder=new Option(t('Выберите группу'),'');placeholder.dataset.i18n='Выберите группу';
   fields.group_id.replaceChildren(placeholder,...groups.map(g=>new Option(g.name,g.id)));fields.group_id.value=value;render();
  }
 };
}
