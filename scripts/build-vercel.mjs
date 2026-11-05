import {cp,mkdir,copyFile} from 'node:fs/promises';
const out=new URL('../vercel-static/',import.meta.url),web=new URL('../web/',import.meta.url);
await mkdir(out,{recursive:true});await cp(web,new URL('static/',out),{recursive:true});
for(const name of ['index.html','phone.html','sw.js','manifest.webmanifest'])await copyFile(new URL(name,web),new URL(name,out));
console.log('QatysAI frontend built. No Python, models, database or credentials included.');
