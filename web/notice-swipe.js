// Horizontal dismissal; vertical scrolling and interactive controls keep working.
export function attachNoticeSwipe(row,onDismiss){
 let start=null,dx=0,horizontal=false;
 row.addEventListener('pointerdown',event=>{
  if(event.button!==0||event.target.closest('button,a,summary,input,select'))return;
  start={x:event.clientX,y:event.clientY,id:event.pointerId};dx=0;horizontal=false;
 });
 row.addEventListener('pointermove',event=>{
  if(!start||event.pointerId!==start.id)return;
  const x=event.clientX-start.x,y=event.clientY-start.y;
  if(!horizontal&&Math.abs(y)>12&&Math.abs(y)>Math.abs(x)){start=null;return;}
  if(!horizontal&&Math.abs(x)>12&&Math.abs(x)>Math.abs(y)*1.3){horizontal=true;row.setPointerCapture(event.pointerId);}
  if(horizontal){dx=x;row.style.transform='translateX('+Math.max(-150,Math.min(150,dx))+'px)';row.style.opacity=String(Math.max(.4,1-Math.abs(dx)/250));}
 });
 function reset(){start=null;horizontal=false;dx=0;row.style.transform='';row.style.opacity='';}
 row.addEventListener('pointerup',()=>{const dismiss=horizontal&&Math.abs(dx)>=75;reset();if(dismiss)onDismiss();});
 row.addEventListener('pointercancel',reset);
}
