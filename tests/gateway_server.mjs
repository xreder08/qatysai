// TLS wrapper for the Node relay test. Test certificate only, loopback only.
import https from 'node:https';
import fs from 'node:fs';
import path from 'node:path';
import gateway from '../api/gateway.mjs';
const handler=gateway.listeners('request')[0],web=path.resolve('web');
const server=https.createServer({cert:fs.readFileSync('certs/server.pem'),key:fs.readFileSync('certs/server-key.pem')},(req,res)=>{
 const pathname=new URL(req.url,'https://test.invalid').pathname;
 const relative=pathname==='/'?'index.html':pathname==='/phone'||pathname.startsWith('/phone/')?'phone.html':pathname.startsWith('/static/')?pathname.slice(8):null;
 if(relative!==null){const file=path.resolve(web,relative);if(!file.startsWith(web+path.sep)||!fs.existsSync(file)){res.writeHead(404);return res.end();}res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':file.endsWith('.html')?'text/html':'application/octet-stream');return res.end(fs.readFileSync(file));}
 handler(req,res);
});
for(const handler of gateway.listeners('upgrade'))server.on('upgrade',handler);
server.listen(9555,'127.0.0.1');
