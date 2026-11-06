const categories={
 sighting:['Ученик замечен','success','check'],
 arrived:['Пришёл на занятие','success','check'],
 late:['Опоздание','warning','clock'],
 lesson_missing:['Присутствие не подтверждено','warning','person'],
 lesson_absence:['Не замечен за всю пару','warning','person'],
 entry_missing:['Не появился на паре','warning','person'],
 missed_next_lesson:['Не появился на следующей паре','warning','person'],
 long_absence:['Долго не виден','warning','clock'],
 wrong_room:['Другой кабинет','warning','room'],
 pattern:['Повторные опоздания и пропуски','warning','clock'],
 demo_absence:['Сообщение об отсутствии','warning','person'],
 admin_test:['Сообщение администратора','info','bell']
};
const paths={check:'M5 12l4 4L19 6',clock:'M12 8v4l3 2 M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',person:'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M5 21v-2a7 7 0 0 1 10-6 M19 15v3 M19 21v.01',room:'M4 21V3h12v18 M1 21h19 M12 12h.01 M20 8l3 3-3 3 M17 11h6',bell:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9 M10 21h4'};
export function noticeIcon(kind){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');
 const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',paths[kind]||paths.bell);svg.append(path);return svg;
}
export function noticeDesign(n){
 const [title,tone,icon]=categories[n.kind?.replace(/^presentation_/,'')]||['Новое сообщение','info','bell'];
 const body=(n.message||'').replace(/^Сообщение администратора:\s*/,'').replace(/\s*Отметки посещаемости не изменены\.$/,'');
 return {title,tone:n.resolved_at?'neutral':tone,icon,body};
}
