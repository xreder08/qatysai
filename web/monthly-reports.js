import {t,locale,onLanguageChange} from './i18n.js';
const number=value=>new Intl.NumberFormat(locale(),{maximumFractionDigits:2}).format(value);
function text(tag,value,translate=true){const el=document.createElement(tag);if(translate){el.dataset.i18n=value;el.textContent=t(value);}else el.textContent=value;return el;}
export function initMonthlyReports({api}){
 const root=document.querySelector('#report-workspace'),form=document.querySelector('#monthly-form'),status=document.querySelector('#monthly-status'),body=document.querySelector('#monthly-people'),head=document.querySelector('#monthly-head'),metrics=document.querySelector('#monthly-totals');
 const group=document.querySelector('#report-group'),groupLabel=group.closest('label');document.querySelector('#report-group-global').append(groupLabel);
 let data=null,revision=0;
 const currentMonth=()=>new Date(Date.now()+5*3600000).toISOString().slice(0,7);
 form.elements.month.value=currentMonth();
 function mode(value){root.querySelectorAll('[data-report-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.reportMode===value)));root.querySelectorAll('[data-report-panel]').forEach(panel=>panel.hidden=panel.dataset.reportPanel!==value);}
 root.querySelectorAll('[data-report-mode]').forEach(button=>button.onclick=()=>mode(button.dataset.reportMode));
 function clear(){revision++;data=null;body.replaceChildren();head.replaceChildren();metrics.replaceChildren();status.textContent='';delete status.dataset.i18n;}
 function query(){if(!group.value)throw new Error(t('Выберите назначенную группу'));if(!form.elements.month.value)throw new Error(t('Выберите месяц'));return new URLSearchParams({group_id:group.value,month:form.elements.month.value,academic_minutes:form.elements.academic_minutes.value,specialty:form.elements.specialty.value.trim(),course:form.elements.course.value});}
 function render(){
  if(!data)return;head.replaceChildren();body.replaceChildren();metrics.replaceChildren();
  const row=document.createElement('tr');row.append(text('th','№',false),text('th','Ученик'));
  for(let day=1;day<=data.day_count;day++)row.append(text('th',String(day),false));
  for(const source of ['Всего пропущено','По уважительной причине','Без уважительной причины','Не подтверждено, часов'])row.append(text('th',source));head.append(row);
  for(const [i,p] of data.people.entries()){
   const row=document.createElement('tr');row.append(text('td',String(i+1),false),text('td',p.name,false));
   for(const entry of p.days){const value=!entry.lessons?'—':entry.unknown?(entry.missed?number(entry.missed)+' + ?':'?'):number(entry.missed);const cell=text('td',value,false);if(entry.unknown){cell.className='monthly-unknown';cell.title=t('Данных недостаточно. Не включено в пропущенные часы.');}row.append(cell);}
   for(const key of ['missed','excused','unexcused','unknown'])row.append(text('td',number(p[key]),false));body.append(row);
  }
  if(!data.people.length){const row=document.createElement('tr'),cell=text('td','В группе нет действующих зарегистрированных учеников.');cell.colSpan=data.day_count+6;row.append(cell);body.append(row);}
  for(const [key,label] of [['missed','Всего пропущено'],['excused','По уважительной причине'],['unexcused','Без уважительной причины'],['unknown','Не подтверждено, часов']]){
   const item=document.createElement('div');item.append(text('span',label),text('strong',number(data.totals[key]),false));metrics.append(item);
  }
  status.replaceChildren(text('span','Учтены только завершённые пары по расписанию.'));
  if(data.untimed_records)status.append(document.createTextNode(' '),text('span',t('Записей без времени пары: {count}. Часы по ним не рассчитаны.',{count:data.untimed_records}),false));
 }
 form.addEventListener('input',clear);form.addEventListener('change',clear);group.addEventListener('change',clear);
 form.onsubmit=async event=>{
  event.preventDefault();const button=document.querySelector('#monthly-show');button.disabled=true;const version=++revision;
  try{const result=await api('/api/attendance/monthly?'+query());if(version!==revision)return;data=result;render();}
  catch(error){if(version===revision){clear();status.textContent=error.message;}}
  finally{button.disabled=false;}
 };
 document.querySelector('#monthly-export').onclick=async()=>{
  const button=document.querySelector('#monthly-export');button.disabled=true;
  try{
   const params=query(),response=await fetch('/api/attendance/monthly.xlsx?'+params,{credentials:'include'});
   if(!response.ok){const error=await response.json();throw new Error(typeof error.detail==='string'?t(error.detail):t('Не удалось выгрузить отчёт'));}
   const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download='Сабаққа қатысу-'+params.get('month')+'.xlsx';link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
   status.replaceChildren(text('span','Месячный табель Excel сформирован.'));
  }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
 };
 onLanguageChange(render);
 return {clear(){clear();form.reset();form.elements.month.value=currentMonth();mode('summary');}};
}
