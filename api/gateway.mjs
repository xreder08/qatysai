// Same-origin HTTP/WSS relay only. AI, SQLite and frames stay on the laptop.
import http from 'node:http';
import https from 'node:https';
import fs from 'node:fs';
import {WebSocket,WebSocketServer} from 'ws';

const upstream=new URL(process.env.BACKEND_URL||'https://localhost:8443');
if(upstream.protocol!=='https:'||upstream.username||upstream.password||upstream.pathname!=='/'||upstream.search||upstream.hash)throw new Error('BACKEND_URL must be one HTTPS origin');
const origin=process.env.PUBLIC_SITE_URL?.replace(/\/$/,'');
if(!origin||new URL(origin).origin!==origin||!origin.startsWith('https://'))throw new Error('PUBLIC_SITE_URL must be the exact public HTTPS origin');
const agent=new https.Agent({keepAlive:true,...(process.env.BACKEND_CA_FILE?{ca:fs.readFileSync(process.env.BACKEND_CA_FILE)}:{})});
const hops=new Set(['connection','upgrade','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','host','forwarded','x-forwarded-for','x-forwarded-host','x-forwarded-proto']);
function target(req){
 const url=new URL(req.url,'https://relay.invalid'),route=url.searchParams.get('__route')||url.pathname;
 if(!/^\/(api\/[a-zA-Z0-9_./-]+|health|ws\/camera\/preview|ws\/cameras\/\d+\/preview)$/.test(route)||route.includes('..')||route.includes('//')||route==='/api/gateway')throw new Error('Invalid route');
 url.searchParams.delete('__route');const dest=new URL(upstream);dest.pathname=route;dest.search=url.searchParams.toString();return dest;
}
function allowed(req){return !req.headers.origin?['GET','HEAD'].includes(req.method):req.headers.origin===origin;}
function headers(req){return {...Object.fromEntries(Object.entries(req.headers).filter(([key])=>!hops.has(key))),host:upstream.host,origin};}
function failure(res,code,message,extra={}){res.writeHead(code,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});res.end(JSON.stringify({detail:message,...extra}));}
const server=http.createServer((req,res)=>{
 if(!allowed(req))return failure(res,403,'Недопустимый источник запроса');
 let dest;try{dest=target(req);}catch{return failure(res,404,'Не найдено');}
 if(dest.pathname.startsWith('/ws/'))return failure(res,426,'Требуется WebSocket');
 let remote,timer,finished=false,bytes=0;
 const unavailable='Связь с сервером на ноутбуке временно прервалась. Подождите несколько секунд и повторите действие.';
 function fail(code,message,extra){if(finished||res.destroyed||res.writableEnded)return;finished=true;failure(res,code,message,extra);}
 function retry(attempt){
  // Only reads can be replayed. Never repeat login, registration or notification
  // mutations after an ambiguous upstream failure.
  if(attempt!==0||!['GET','HEAD'].includes(req.method)||finished||res.headersSent||res.destroyed)return false;
  timer=setTimeout(()=>send(1),350);return true;
 }
 function send(attempt){
  if(finished||res.destroyed)return;
  let responded=false;
  const outgoing=https.request(dest,{method:req.method,headers:headers(req),agent,timeout:25000},response=>{
   responded=true;
   const status=response.statusCode||502,type=String(response.headers['content-type']||'').toLowerCase();
   if(status>=500&&!type.includes('json')){
    response.on('error',()=>{});
    response.resume();
    if(retry(attempt))return;
    fail(503,unavailable+' (HTTP '+status+')',{upstream_status:status});return;
   }
   const responseHeaders=Object.fromEntries(Object.entries(response.headers).filter(([key])=>!hops.has(key)));
   responseHeaders['cache-control']='no-store';res.writeHead(status,responseHeaders);response.pipe(res);
   response.on('error',()=>res.destroy());
  });
  remote=outgoing;
  outgoing.on('timeout',()=>outgoing.destroy());
  outgoing.on('error',()=>{if(responded)return;if(res.headersSent)res.destroy();else if(!retry(attempt))fail(503,unavailable);});
  if(attempt===0)req.pipe(outgoing);else outgoing.end();
 }
 req.on('data',data=>{bytes+=data.length;if(bytes>6_100_000){fail(413,'Слишком большой запрос');remote?.destroy();}});
 req.on('aborted',()=>{finished=true;clearTimeout(timer);remote?.destroy();});res.on('close',()=>{finished=true;clearTimeout(timer);remote?.destroy();});send(0);
});
const wss=new WebSocketServer({noServer:true,maxPayload:200001,perMessageDeflate:false});
server.on('upgrade',(req,socket,head)=>{
 if(req.headers.origin!==origin){socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');return;}
 let dest;try{dest=target(req);}catch{socket.end('HTTP/1.1 404 Not Found\r\n\r\n');return;}
 if(!/^\/ws\/(camera\/preview|cameras\/\d+\/preview)$/.test(dest.pathname)){socket.end('HTTP/1.1 404 Not Found\r\n\r\n');return;}
 dest.protocol='wss:';
 const remote=new WebSocket(dest,{headers:{Origin:origin,Cookie:req.headers.cookie||''},agent,handshakeTimeout:10000,maxPayload:200001,perMessageDeflate:false});
 let local;
 socket.on('close',()=>remote.terminate());remote.on('error',()=>{if(local)local.close(1013);else socket.end('HTTP/1.1 503 Service Unavailable\r\n\r\n');});
 remote.on('open',()=>wss.handleUpgrade(req,socket,head,ws=>{
  local=ws;
  ws.on('message',(data,binary)=>{if(remote.readyState===WebSocket.OPEN&&remote.bufferedAmount<400002)remote.send(data,{binary});else ws.close(1013);});
  ws.on('close',()=>remote.close());ws.on('error',()=>remote.terminate());
 }));
 remote.on('message',(data,binary)=>{if(local?.readyState===WebSocket.OPEN){if(local.bufferedAmount<400002)local.send(data,{binary});else local.close(1013);}});
 remote.on('close',(code)=>{if(local?.readyState===WebSocket.OPEN)local.close([1000,1001,1007,1008,1013].includes(code)?code:1013);else if(!local)socket.destroy();});
});
export default server;
