#!/usr/bin/env node
'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const args = process.argv.slice(2);
const option = key => args[args.indexOf(key) + 1];
const data = JSON.parse(fs.readFileSync(option('--data'), 'utf8'));
const statePath = option('--state');
const months = [...data.months].sort();
const ids = data.neighborhoods.map(n => n.id).sort();
const defaultReport = {left:ids[0], right:ids[1], start:months[0], end:months.at(-1), swapped:false};
const fields = Object.keys(defaultReport);
const legacy = process.env.REPORT_COMPAT_V1 === '1';
let report;
try {
  report = JSON.parse(fs.readFileSync(statePath, 'utf8'));
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
  report = defaultReport;
}
report = {...report, revision: report.revision ?? 1};

function valid(value) {
  return ids.includes(value.left) && ids.includes(value.right) && value.left !== value.right &&
    months.includes(value.start) && months.includes(value.end) && value.start <= value.end &&
    typeof value.swapped === 'boolean';
}

function send(res, status, value) {
  res.writeHead(status, {'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(value));
}

const server = http.createServer(async (req, res) => {
  try {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    if (pathname === '/api/report') {
      if (req.method === 'GET') return send(res, 200, report);
      if (req.method !== 'PUT') return send(res, 405, {});
      const chunks = [];
      for await (const chunk of req) {
        chunks.push(chunk);
        if (chunks.length > 64) return send(res, 413, {});
      }
      const input = JSON.parse(Buffer.concat(chunks));
      if (!Number.isSafeInteger(input.revision)) return send(res, 400, {});
      if (!legacy && input.revision !== report.revision) return send(res, 409, report);
      if (!valid(input)) return send(res, 400, {});
      if (!fields.every(key => input[key] === report[key]) || !fs.existsSync(statePath)) {
        const content = Object.fromEntries(fields.map(key => [key, input[key]]));
        const next = {...content, revision:legacy || fields.every(key => input[key] === report[key])
          ? report.revision : report.revision + 1};
        const temp = statePath + '.new';
        fs.writeFileSync(temp, JSON.stringify(legacy ? content : next));
        fs.renameSync(temp, statePath);
        report = next;
      }
      return send(res, 200, report);
    }
    if (pathname === '/data') return send(res, 200, data);
    if (pathname === '/' || pathname === '/client.js') {
      const file = pathname === '/' ? 'index.html' : 'client.js';
      const type = file === 'index.html' ? 'text/html' : 'text/javascript';
      res.writeHead(200, {'Content-Type':type+'; charset=utf-8'});
      return res.end(fs.readFileSync(path.join(__dirname, 'web01', file)));
    }
    res.writeHead(404).end();
  } catch (error) {
    if (error instanceof SyntaxError) return send(res, 400, {});
    console.error(error);
    res.writeHead(500).end();
  }
});
server.listen(Number(option('--port')), option('--host'));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
