import kk from './locales/kk.js';

const STORAGE_KEY='qatysai-language';
const listeners=new Set(),textSources=new WeakMap(),attributeSources=new WeakMap(),boundControls=new WeakSet();
const attributes=['placeholder','title','aria-label','alt'];
const selector=['[data-i18n]',...attributes.map(name=>'[data-i18n-'+name+']')].join(',');
const reverse=new Map(Object.entries(kk).map(([ru,value])=>[value,ru]));
let current='ru',initialized=false,observer;
try{if(globalThis.localStorage?.getItem(STORAGE_KEY)==='kk')current='kk';}catch{}

const patterns=[
  [/^Для пары нужна камера кабинета (.+)\. Проверьте кабинет в настройках камеры и расписании\.$/,(_,room)=>'Сабаққа '+room+' кабинетінің камерасы қажет. Камера баптаулары мен кестедегі кабинетті тексеріңіз.'],
  [/^Шаг (\d+) из (\d+)$/,(_,step,total)=>step+' / '+total+'-қадам'],
  [/^Выбрано: (\d+)$/,(_,n)=>'Таңдалды: '+n],
  [/^(\d+) образц(?:ов|а)?$/,(_,n)=>n+' үлгі'],
  [/^Сохранено (\d+) эмбеддингов$/,(_,n)=>n+' эмбеддинг сақталды'],
  [/^Собрано (\d+) из (\d+) образцов$/,(_,count,total)=>count+' / '+total+' үлгі жиналды'],
  [/^(\d+) новых$/,(_,n)=>n+' жаңа'],
  [/^Новых: (\d+)$/,(_,n)=>'Жаңа: '+n],
  [/^Всего: (\d+)$/,(_,n)=>'Барлығы: '+n],
  [/^В кабинете: (\d+)$/,(_,n)=>'Кабинетте: '+n],
  [/^Не видны: (\d+)$/,(_,n)=>'Көрінбейді: '+n],
  [/^Опоздали: (\d+)$/,(_,n)=>'Кешіккендер: '+n],
  [/^Опоздал · (\d+) мин$/,(_,n)=>'Кешікті · '+n+' мин'],
  [/^Уведомления(?: · |: )(\d+)$/,(_,n)=>'Хабарламалар · '+n],
  [/^Здравствуйте, (.+)$/,(_,name)=>'Сәлеметсіз бе, '+name],
  [/^Группа: (.+)$/,(_,name)=>'Топ: '+name],
  [/^Группы куратора (.+)$/,(_,name)=>name+' кураторының топтары'],
  [/^Дети родителя (.+)$/,(_,name)=>name+' ата-анасының балалары'],
  [/^Логин: (.+)$/,(_,login)=>'Логин: '+login],
  [/^Ещё: (.+)$/,(_,name)=>'Қосымша: '+name],
  [/^Обновить биометрию: (.+)$/,(_,name)=>'Биометрияны жаңарту: '+name],
  [/^Группа участника (.+)$/,(_,name)=>name+' қатысушының тобы'],
  [/^Кабинет камеры (.+)$/,(_,name)=>name+' камерасының кабинеті'],
  [/^Роль камеры (.+)$/,(_,name)=>name+' камерасының рөлі'],
  [/^Группа камеры (.+)$/,(_,name)=>name+' камерасының тобы'],
  [/^Настроить камеру (.+)$/,(_,name)=>name+' камерасын баптау'],
  [/^Ещё действия камеры (.+)$/,(_,name)=>name+' камерасының қосымша әрекеттері'],
  [/^Поток камеры (.+)$/,(_,name)=>name+' камерасының ағыны'],
  [/^Удалить уведомление: (.+)$/,(_,title)=>'Хабарламаны жою: '+t(title)],
  [/^Отметка: (.+)$/,(_,name)=>'Белгі: '+name],
  [/^Кабинет: (.+)$/,(_,room)=>'Кабинет: '+room],
  [/^Кабинет \/ место: (.+)$/,(_,room)=>'Кабинет / орын: '+room],
  [/^Параметры камеры (.+)$/,(_,name)=>name+' камерасының баптаулары'],
  [/^Есть похожие участники: (.+)$/,(_,names)=>'Ұқсас қатысушылар бар: '+names],
  [/^Нужен новый скан для (.+)$/,(_,model)=>model+' үшін қайта сканерлеу қажет'],
  [/^У входа: (.+)$/,(_,time)=>'Кіреберісте: '+time],
  [/^(.+) · (Работает|Нет связи|Плохой обзор)$/,(_,name,status)=>name+' · '+t(status)],
  [/^(.+) · кабинет (.+)$/,(_,name,room)=>name+' · кабинет '+room],
  [/^(Данных недостаточно|Подтверждено камерой|Отметка куратора) · данных камеры (\d+) мин$/,(_,status,minutes)=>t(status)+' · камера деректері '+minutes+' мин'],
  [/^С начала пары: присутствие подтверждено (\d+) · опоздали (\d+)( · короткие отлучки без уведомлений\.)?$/,(_,present,late,tail)=>'Сабақ басталғалы: қатысуы расталғандар '+present+' · кешіккендер '+late+(tail?' · қысқа уақытқа шығу туралы хабарланбайды.':'')],
  [/^Итог: были (\d+) · опоздали (\d+) · не подтверждены (\d+) · отсутствовали \(вручную\) (\d+)$/,(_,present,late,unconfirmed,absent)=>'Қорытынды: қатысты '+present+' · кешікті '+late+' · расталмаған '+unconfirmed+' · қатыспады (қолмен) '+absent],
  [/^Расписание не задано: показано присутствие за день\. Опоздания без времени начала пары не определяются\. · короткие отлучки без уведомлений\.$/,()=>t('Расписание не задано: показано присутствие за день. Опоздания без времени начала пары не определяются.')+' · '+t('короткие отлучки без уведомлений.')],
  [/^Нужно: (.+)$/,(_,items)=>'Қажет: '+items.split(', ').map(item=>t(item)).join(', ')],
  [/^(\d+) участников · (\d+) камер$/,(_,people,cameras)=>people+' қатысушы · '+cameras+' камера'],
  [/^Последние (\d+) дней · завершённые пары\. Неподтверждённое присутствие не означает прогул\.$/,(_,n)=>'Соңғы '+n+' күн · аяқталған сабақтар. Расталмаған қатысу сабақтан қашты дегенді білдірмейді.'],
  [/^Дата удаления данных: (.+)\. Срок хранения и образцы лица сохраняются\.$/,(_,date)=>'Деректерді жою күні: '+date+'. Сақтау мерзімі мен бет үлгілері өзгермейді.'],
  [/^(Пользователь|Куратор) создан\. Логин: (.+) · Пароль: (.+)\. Показываем один раз — передайте лично\.$/,(_,role,login,password)=>(role==='Куратор'?'Куратор':'Пайдаланушы')+' құрылды. Логин: '+login+' · Құпиясөз: '+password+'. Бір рет көрсетіледі — жеке тапсырыңыз.'],
  [/^Удалить (.+) и его эмбеддинги и события\?$/,(_,name)=>name+' деректерін, эмбеддингтері мен оқиғаларын жою керек пе?'],
  [/^Удалить кабинет «(.+)» и его уведомления\?$/,(_,name)=>'«'+name+'» кабинеті мен оның хабарламаларын жою керек пе?'],
  [/^Отозвать доступ камеры «(.+)»\? Телефон перестанет передавать видео\.$/,(_,name)=>'«'+name+'» камерасының қолжетімділігін қайтарып алу керек пе? Телефон бейне жіберуді тоқтатады.'],
  [/^Удалить камеру «(.+)»\? Доступ телефона закроется\. Прошлые события сохранятся\.$/,(_,name)=>'«'+name+'» камерасын жою керек пе? Телефонның қолжетімділігі жабылады. Бұрынғы оқиғалар сақталады.'],
  [/^Сообщение добавлено в кабинет куратора\. Push отправляется на (\d+) устройств\.$/,(_,n)=>'Хабарлама куратор кабинетіне қосылды. Push '+n+' құрылғыға жіберілуде.'],
  [/^Push отправляется на (\d+) устройств\.$/,(_,n)=>'Push '+n+' құрылғыға жіберілуде.'],
  [/^Не удалось настроить push: (.+)$/,(_,reason)=>'Push баптау мүмкін болмады: '+t(reason)],
  [/^Лицо ([\d.,]+) px · сходство ([\d.,]+)(.*)$/,(_,size,similarity,tail)=>'Бет '+size+' px · ұқсастық '+similarity+t(tail)],
  [/^(USB видео|Видео) ([\d.,]+) FPS · AI ([\d.,]+) FPS · (\d+) лиц · детекция ([\d.,]+) мс · эмбеддинги ([\d.,]+) мс$/,(_,kind,fps,ai,faces,detect,embedding)=>(kind==='USB видео'?'USB бейне':'Бейне')+' '+fps+' FPS · AI '+ai+' FPS · '+faces+' бет · детекция '+detect+' мс · эмбеддингтер '+embedding+' мс'],
  [/^(\d+) лиц · детекция ([\d.,]+) мс · эмбеддинги ([\d.,]+) мс · ответ ([\d.,]+) мс$/,(_,faces,detect,embedding,network)=>faces+' бет · детекция '+detect+' мс · эмбеддингтер '+embedding+' мс · жауап '+network+' мс'],
  [/^Трек (\d+) · det ([\d.,]+) · blur ([\d.,]+) · свет ([\d.,]+) · запас ([\d.,]+)$/,(_,track,det,blur,light,margin)=>'Трек '+track+' · det '+det+' · blur '+blur+' · жарық '+light+' · айырма '+margin],
  [/^Трек (\d+) · лицо ([\d.,]+) px · свет ([\d.,]+) · резкость ([\d.,]+) · det ([\d.,]+)$/,(_,track,size,light,blur,score)=>'Трек '+track+' · бет '+size+' px · жарық '+light+' · айқындық '+blur+' · det '+score],
  [/^(.+)\. Сохранено (\d+) эмбеддингов\. Данные будут удалены (.+)\.$/,(_,name,count,date)=>name+'. '+count+' эмбеддинг сақталды. Деректер '+date+' жойылады.'],
  [/^(.+), группа (.+) — отсутствует на паре\.$/,(_,name,group)=>name+', топ '+group+' — сабақта жоқ.'],
  [/^На паре «(.+)», кабинет (.+), ученик не обнаруживается (\d+) мин\. Требуется проверка; уход не доказан\.$/,(_,lesson,room,minutes)=>'«'+lesson+'» сабағында, '+room+' кабинетінде студент '+minutes+' мин бойы анықталмады. Тексеру қажет; кетуі дәлелденбеген.'],
  [/^Опоздание: первое появление на паре «(.+)» в кабинете (.+) — через (\d+) мин после начала\. Камера работала; время вне её обзора не устанавливается\.$/,(_,lesson,room,minutes)=>'Кешігу: «'+lesson+'» сабағында, '+room+' кабинетінде сабақ басталғаннан '+minutes+' мин кейін алғаш көрінді. Камера жұмыс істеді; оның көру аймағынан тыс уақыт анықталмайды.'],
  [/^Присутствие ученика на паре «(.+)», кабинет (.+), не подтверждено спустя (\d+) мин после начала\. Камера работает, но ученика не обнаружила\. Проверьте ситуацию; отсутствие и его причина требуют подтверждения\.$/,(_,lesson,room,minutes)=>'«'+lesson+'» сабағы, '+room+' кабинеті: сабақ басталғаннан '+minutes+' мин кейін студенттің қатысуы расталмады. Камера жұмыс істеп тұр, бірақ студентті анықтамады. Жағдайды тексеріңіз; қатыспауы мен себебі растауды қажет етеді.'],
  [/^Замечен у входа в (.+)\. Присутствие на паре «(.+)», кабинет (.+), не подтверждено спустя (\d+) мин\. Проверьте ситуацию; местонахождение неизвестно\.$/,(_,time,lesson,room,minutes)=>'Кіреберісте '+time+' көрінді. «'+lesson+'» сабағында, '+room+' кабинетінде қатысуы '+minutes+' мин кейін расталмады. Жағдайды тексеріңіз; орналасқан жері белгісіз.'],
  [/^Был замечен на предыдущей паре «(.+)» в (.+), но на паре «(.+)», кабинет (.+), не появился спустя (\d+) мин\. Проверьте причину; уход из колледжа не подтверждён\.$/,(_,previous,time,lesson,room,minutes)=>'Алдыңғы «'+previous+'» сабағында '+time+' көрінді, бірақ «'+lesson+'» сабағына, '+room+' кабинетіне '+minutes+' мин кейін келмеді. Себебін тексеріңіз; колледжден кеткені расталмаған.'],
  [/^(.+) \(группа (.+)\) замечен в кабинете (.+) у другой группы\. Присутствие на своей паре не подтверждено\. Проверьте расписание или перенос пары\.$/,(_,name,group,room)=>name+' ('+group+' тобы) басқа топтың '+room+' кабинетінде көрінді. Өз сабағына қатысуы расталмаған. Кестені немесе сабақтың ауыстырылғанын тексеріңіз.'],
  [/^За (\d+) дней: опоздания — (\d+) \((\d+) мин\), отсутствие подтверждено куратором — (\d+), присутствие не подтверждено — (\d+)\. Требуется внимание куратора\. Неподтверждённые пары не означают прогул\.$/,(_,days,late,minutes,absent,unconfirmed)=>days+' күнде: кешігу — '+late+' ('+minutes+' мин), куратор растаған қатыспау — '+absent+', қатысуы расталмаған — '+unconfirmed+'. Куратордың назары қажет. Расталмаған сабақтар сабақтан қашты дегенді білдірмейді.'],
];

export function language(){return current;}
export function locale(){return current==='kk'?'kk-KZ':'ru-RU';}
export function t(source,params={}){
  if(source===null||source===undefined)return '';
  const interpolate=value=>value.replace(/\{([a-zA-Z_][\w]*)\}/g,(match,key)=>Object.prototype.hasOwnProperty.call(params,key)?String(params[key]):match);
  const input=String(source),expanded=interpolate(input);
  let result=input;
  if(current==='kk'){
    const exact=Object.prototype.hasOwnProperty.call(kk,input.trim()),base=exact?input:expanded,trimmed=base.trim();
    let translation=exact?kk[trimmed]:undefined;
    if(translation===undefined)for(const [pattern,replace] of patterns){
      if(pattern.test(trimmed)){translation=trimmed.replace(pattern,replace);break;}
    }
    // Unknown composites are deliberately left intact: a student's or group's name
    // may equal an interface word. Only explicit copy and typed patterns translate.
    if(translation!==undefined){const start=base.indexOf(trimmed);result=base.slice(0,start)+translation+base.slice(start+trimmed.length);}
  }
  return interpolate(result);
}

function original(value){return reverse.get(value.trim())||value;}
function ownText(element,source){
  const nodes=[...element.childNodes].filter(node=>node.nodeType===3&&node.nodeValue.trim());
  if(source){
    if(!nodes.length){const node=document.createTextNode(t(source));textSources.set(node,{source,last:node.nodeValue});element.prepend(node);}
    else nodes.forEach((node,index)=>{const value=index===0?t(source):'';textSources.set(node,{source:index===0?source:'',last:value});if(node.nodeValue!==value)node.nodeValue=value;});
    return;
  }
  for(const node of nodes){
    let saved=textSources.get(node);
    if(!saved||node.nodeValue!==saved.last)saved={source:original(node.nodeValue),last:node.nodeValue};
    const value=t(saved.source);saved.last=value;textSources.set(node,saved);if(node.nodeValue!==value)node.nodeValue=value;
  }
}
export function translateElement(element){
  if(!(element instanceof Element))return;
  if(element.hasAttribute('data-i18n'))ownText(element,element.getAttribute('data-i18n'));
  for(const name of attributes){
    const marker='data-i18n-'+name;if(!element.hasAttribute(marker))continue;
    let saved=attributeSources.get(element);if(!saved){saved={};attributeSources.set(element,saved);}
    const explicit=element.getAttribute(marker);
    const existing=element.getAttribute(name)||'';
    let entry=saved[name];if(!entry||(!explicit&&existing!==entry.last))entry={source:original(existing),last:existing};
    const value=t(explicit||entry.source);entry.last=value;saved[name]=entry;
    if(existing!==value)element.setAttribute(name,value);
  }
}
function translateTree(root){
  if(root instanceof Element&&root.matches(selector))translateElement(root);
  if(root.querySelectorAll)root.querySelectorAll(selector).forEach(translateElement);
}
function bindControl(control){
  control.value=current;
  const wrapper=control.closest('.language-control');
  if(wrapper&&!wrapper.querySelector('.language-globe')){
    const icon=(className,path)=>{
      const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.classList.add(className);
      svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.6');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
      const shape=document.createElementNS(svg.namespaceURI,'path');shape.setAttribute('d',path);svg.append(shape);return svg;
    };
    wrapper.prepend(icon('language-globe','M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M3 12h18 M12 3c3 3 4 6 4 9s-1 6-4 9c-3-3-4-6-4-9s1-6 4-9'));
    wrapper.append(icon('language-chevron','m6 9 6 6 6-6'));
  }
  if(boundControls.has(control))return;
  boundControls.add(control);control.addEventListener('change',()=>setLanguage(control.value));
}
export function setLanguage(value){
  const next=value==='kk'?'kk':'ru',changed=next!==current;current=next;
  try{globalThis.localStorage?.setItem(STORAGE_KEY,current);}catch{}
  if(typeof document!=='undefined'){
    document.documentElement.lang=current;
    translateTree(document);
    document.querySelectorAll('[data-language-control],#language-select').forEach(bindControl);
  }
  if(changed){
    listeners.forEach(listener=>listener(current));
    if(typeof window!=='undefined')window.dispatchEvent(new CustomEvent('qatysai:languagechange',{detail:{language:current,locale:locale()}}));
  }
}
export function onLanguageChange(listener){listeners.add(listener);return()=>listeners.delete(listener);}
export function initI18n(){
  if(initialized||typeof document==='undefined')return;initialized=true;
  setLanguage(current);
  observer=new MutationObserver(records=>{
    const roots=new Set();
    for(const record of records){
      if(record.type==='attributes')roots.add(record.target);
      else if(record.type==='characterData'){if(record.target.parentElement?.matches(selector))roots.add(record.target.parentElement);}
      else{
        if(record.target instanceof Element&&record.target.matches(selector))roots.add(record.target);
        record.addedNodes.forEach(node=>{if(node.nodeType===1)roots.add(node);});
      }
    }
    roots.forEach(root=>{translateTree(root);root.querySelectorAll?.('[data-language-control],#language-select').forEach(bindControl);});
  });
  observer.observe(document.documentElement,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['data-i18n',...attributes.map(name=>'data-i18n-'+name),...attributes]});
}
if(typeof document!=='undefined'){
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initI18n,{once:true});
  else initI18n();
}
