#!/usr/bin/env node
'use strict';
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const args=process.argv.slice(2),opt=k=>args[args.indexOf(k)+1];
const data=JSON.parse(fs.readFileSync(opt('--data'),'utf8'));
const assets=fs.existsSync(path.join(__dirname,'index.html'))?__dirname:path.join(__dirname,'site');
const server=http.createServer((req,res)=>{
 const p=new URL(req.url,'http://localhost').pathname;
 if(p==='/data'){res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(data));return;}
 const file=p==='/'?'index.html':p==='/client.js'?'client.js':null;
 if(!file){res.writeHead(404).end();return;}
 try{const bytes=fs.readFileSync(path.join(assets,file));res.writeHead(200,{'Content-Type':file.endsWith('html')?'text/html; charset=utf-8':'text/javascript; charset=utf-8'}).end(bytes);}catch(e){console.error(e);res.writeHead(500).end('Asset unavailable');}
});
server.listen(Number(opt('--port')),opt('--host'));
process.on('SIGTERM',()=>server.close(()=>process.exit(0)));
