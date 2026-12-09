const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const routes = {
  '/': ['index.html', 'text/html; charset=utf-8'],
  '/app.js': ['app.js', 'text/javascript; charset=utf-8'],
};

const server = http.createServer((request, response) => {
  const pathname = new URL(request.url, 'http://127.0.0.1').pathname;
  if (!Object.hasOwn(routes, pathname)) {
    response.writeHead(404).end();
    return;
  }
  const [file, contentType] = routes[pathname];
  fs.readFile(path.join(__dirname, file), (error, content) => {
    if (error) {
      response.writeHead(500).end();
      return;
    }
    response.writeHead(200, { 'Content-Type': contentType }).end(content);
  });
});

server.listen(Number(process.env.PORT ?? 4173), '127.0.0.1', () => {
  const port = server.address().port;
  console.log(`Listening on http://127.0.0.1:${port}`);
  process.send?.({ port });
});
