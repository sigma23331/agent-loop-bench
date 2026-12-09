#!/usr/bin/env node
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const args = process.argv.slice(2);
const opt = key => args[args.indexOf(key) + 1];
const data = JSON.parse(fs.readFileSync(opt('--data'), 'utf8'));
const server = http.createServer((req, res) => {
  const pathname = new URL(req.url, 'http://localhost').pathname;
  if (pathname === '/data') {
    res.writeHead(200, {'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(data));
  } else if (pathname === '/' || pathname === '/client.js') {
    const file = pathname === '/' ? 'index.html' : 'client.js';
    res.writeHead(200, {'Content-Type': file.endsWith('html') ? 'text/html; charset=utf-8' : 'text/javascript; charset=utf-8'});
    res.end(fs.readFileSync(path.join(__dirname, 'web01', file)));
  } else res.writeHead(404).end();
});
server.listen(Number(opt('--port')), opt('--host'));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
