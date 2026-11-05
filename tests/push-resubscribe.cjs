const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const nodes={};global.document={querySelector:id=>nodes[id]??={disabled:false,hidden:false,textContent:''}};
 const sub={endpoint:'synthetic',toJSON:()=>({endpoint:'synthetic',keys:{}})};
 const reg={pushManager:{getSubscription:async()=>sub}};
 Object.defineProperty(globalThis,'navigator',{configurable:true,value:{serviceWorker:{register:async()=>reg,ready:Promise.resolve(reg)}}});
 global.window={PushManager:class {},Notification:{}};global.Notification={};
 const calls=[];global.fetch=async(path,options)=>{calls.push([path,options]);return {ok:true,json:async()=>path.endsWith('/config')?{enabled:true,public_key:'synthetic'}:{ok:true}};};
 const capture=fs.readFileSync('web/capture.js','utf8');const url='data:text/javascript;base64,'+Buffer.from(capture).toString('base64');
 const source=fs.readFileSync('web/push.js','utf8').replace("'./capture.js'",JSON.stringify(url));
 const {initPush}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
 await initPush('teacher');
 assert.equal(calls.filter(([path])=>path==='/api/push/subscribe').length,1);
 assert.equal(calls[1][1].credentials,'include');assert.equal(nodes['#push-test'].disabled,false);
 console.log('Push restoration passed. No external send.');
})();
