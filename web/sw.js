// Installable application; deliberately no Cache API or fetch interception.
// API responses, device links, video frames and private data are never cached.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push',event=>{
 let data={};try{data=event.data?.json()||{};}catch{}
 event.waitUntil(self.registration.showNotification(data.title||'QatysAI',{
  body:data.body||'Новое уведомление о посещаемости',tag:data.tag||'qatysai-attendance',
  icon:'/static/icon-192.png',badge:'/static/icon-192.png',data:{url:'/'},renotify:false
 }));
});
self.addEventListener('notificationclick',event=>{
 event.notification.close();event.waitUntil((async()=>{
  const tabs=await self.clients.matchAll({type:'window',includeUncontrolled:true});
  for(const tab of tabs)if(new URL(tab.url).origin===self.location.origin){await tab.focus();return;}
  await self.clients.openWindow('/');
 })());
});
