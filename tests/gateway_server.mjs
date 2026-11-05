// TLS wrapper for the Node relay test. Test certificate only, loopback only.
import https from 'node:https';
import fs from 'node:fs';
import gateway from '../api/gateway.mjs';
const server=https.createServer({cert:fs.readFileSync('certs/server.pem'),key:fs.readFileSync('certs/server-key.pem')},gateway.listeners('request')[0]);
for(const handler of gateway.listeners('upgrade'))server.on('upgrade',handler);
server.listen(9555,'127.0.0.1');
