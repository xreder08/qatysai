// Browser camera lifecycle failures, simulated without accessing physical cameras.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 global.window={isSecureContext:true};let calls=[],stopped=0,failures=[];
 const stream={getTracks:()=>[{stop:()=>stopped++}]};
 Object.defineProperty(globalThis,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia:async constraints=>{calls.push(constraints);if(failures.length)throw {name:failures.shift()};return stream;}}}});
 const source=fs.readFileSync(path.join(__dirname,'../web/capture.js'),'utf8');
 const {openCamera}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
 const video={srcObject:stream,play:async()=>{}};
 failures=['NotReadableError'];await openCamera(video,'user','chosen-device');
 assert.equal(stopped,1);assert.equal(calls.length,2);assert.deepEqual(calls[1],{audio:false,video:{deviceId:{exact:'chosen-device'}}});assert.equal(video.srcObject,stream);
 calls=[];failures=['NotReadableError','NotReadableError'];await assert.rejects(()=>openCamera(video),error=>error.cameraCode==='NotReadableError'&&error.message.includes('занята'));assert.equal(calls.length,2);assert.equal(video.srcObject,null);
 calls=[];failures=['NotAllowedError'];await assert.rejects(()=>openCamera(video),error=>error.message.includes('Доступ к камере запрещён'));assert.equal(calls.length,1);
 calls=[];failures=['NotFoundError'];await assert.rejects(()=>openCamera(video,'user','disconnected-device'),error=>error.message.includes('Камера не найдена'));assert.equal(calls.length,1);
 failures=[];const before=stopped;video.play=async()=>{throw {name:'AbortError'};};await assert.rejects(()=>openCamera(video));assert.equal(stopped,before+1);assert.equal(video.srcObject,null);
 console.log('Camera lifecycle checks passed: native-mode retry, selected-device preserved, permission/not-found errors, failed playback releases tracks.');
})().catch(error=>{console.error(error);process.exitCode=1;});
