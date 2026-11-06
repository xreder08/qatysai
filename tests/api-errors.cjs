// No production endpoints, credentials, camera or saved media.
const {chromium,expect}=require('@playwright/test'),http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..');let browser,mutations=0;
const files={'/static/capture.js':'capture.js','/static/i18n.js':'i18n.js','/static/locales/kk.js':'locales/kk.js'};
const server=http.createServer((req,res)=>{
 if(req.url==='/'){res.setHeader('Content-Type','text/html');return res.end('<html><body></body></html>');}
 if(files[req.url]){res.setHeader('Content-Type','text/javascript');return res.end(fs.readFileSync(path.join(root,'web',files[req.url])));}
 if(req.url==='/api/empty'){res.writeHead(204);return res.end();}
 if(req.url==='/api/ok'){res.setHeader('Content-Type','application/json');return res.end('{"ok":true}');}
 if(req.url==='/api/detail'){res.writeHead(422,{'Content-Type':'application/json'});return res.end(JSON.stringify({detail:'Проверьте согласие'}));}
 if(req.url==='/api/count'){res.setHeader('Content-Type','application/json');return res.end(JSON.stringify({mutations}));}
 if(req.method==='POST')mutations++;
 const code=Number(req.url.split('/').at(-1));res.writeHead(Number.isInteger(code)&&code>=100?code:404,{'Content-Type':'text/html'});res.end('<html>PRIVATE-UPSTREAM-PAGE</html>');
});
(async()=>{try{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage();await page.goto('http://127.0.0.1:'+server.address().port);
 const result=await page.evaluate(async()=>{
  const {api}=await import('/static/capture.js'),errors=[];
  for(const code of [530,502,503,504,401,413,429,200]){try{await api('/api/html/'+code);}catch(e){errors.push({status:e.status,message:e.message});}}
  const options={method:'POST',body:{safe:'synthetic'}};try{await api('/api/html/530',options);}catch{}
  let detail;try{await api('/api/detail');}catch(e){detail={status:e.status,message:e.message};}
  const empty=await api('/api/empty'),ok=await api('/api/ok');
  let network;const real=window.fetch;try{window.fetch=async()=>{throw new TypeError('failed')};await api('/api/ok');}catch(e){network=e.message;}finally{window.fetch=real;}
  return {errors,detail,empty,ok,network,unchanged:typeof options.body==='object'};
 });
 expect(result.errors.map(e=>e.status)).toEqual([530,502,503,504,401,413,429,200]);
 expect(result.errors.every(e=>!e.message.includes('PRIVATE')&&!e.message.includes('непонятный'))).toBe(true);
 expect(result.errors[0].message).toContain('Связь с сервером');expect(result.errors[4].message).toContain('Войдите снова');
 expect(result.detail).toEqual({status:422,message:'Проверьте согласие'});expect(result.empty).toBe(null);expect(result.ok.ok).toBe(true);expect(result.unchanged).toBe(true);expect(result.network).toContain('Проверьте интернет');expect(mutations).toBe(1);
 console.log('API errors passed: HTML 530/502/503/504, expired session, payload/rate limits, malformed 200, empty 204, JSON details, network failure, no HTML leak or duplicate mutation.');
}catch(e){console.error(e);process.exitCode=1;}finally{await browser?.close();await new Promise(resolve=>server.close(resolve));}})();
