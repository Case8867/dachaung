const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { createService } = require('./service');
const directoryPath = process.env.DIRECTORY_FILE && path.resolve(process.env.DIRECTORY_FILE);
const directory = directoryPath ? JSON.parse(fs.readFileSync(directoryPath, 'utf8')) : {};
const dbPath = process.env.DB_PATH || path.join(__dirname, 'data', 'service.sqlite');
fs.mkdirSync(path.dirname(path.resolve(dbPath)), { recursive: true });
const service = createService({ directory, dbPath });
const attempts = new Map();
const server = http.createServer(async (req, res) => {
  res.setHeader('Content-Type', 'application/json; charset=utf-8'); res.setHeader('Cache-Control', 'no-store'); res.setHeader('X-Content-Type-Options', 'nosniff');
  let status = 200, result;
  try {
    if (req.method === 'POST' && /^\/api\/v1\/auth\/wechat(?:\?|$)/.test(req.url)) {
      const ip = req.socket.remoteAddress, cutoff = Date.now() - 60000;
      const hits = (attempts.get(ip) || []).filter(t => t > cutoff);
      if (hits.length >= 120) throw Object.assign(new Error('登录请求过于频繁，请稍后再试'), { status: 429 });
      hits.push(Date.now()); attempts.set(ip, hits);
    }
    let size = 0; const chunks = [];
    for await (const chunk of req) { size += chunk.length; if (size > 65536) throw Object.assign(new Error('请求内容过大'), { status: 413 }); chunks.push(chunk); }
    let body = {}; if (size) { try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { throw Object.assign(new Error('请求格式无效'), { status: 400 }); } }
    const token = String(req.headers.authorization || '').replace(/^Bearer /, '');
    const data = await service.dispatch(req.method, req.url, body, token);
    result = { code: 0, message: 'ok', data };
  } catch (error) { status = error.status || 500; result = { code: status, message: error.status ? error.message : '服务暂不可用，请稍后再试' }; if (!error.status) console.error('Request failed:', error.name); }
  res.writeHead(status); res.end(JSON.stringify(result));
});
server.requestTimeout = 45000; server.headersTimeout = 10000;
const cleanup = setInterval(() => { const cutoff = Date.now() - 60000; for (const [ip, hits] of attempts) if (!hits.some(t => t > cutoff)) attempts.delete(ip); }, 60000); cleanup.unref();
server.listen(Number(process.env.PORT || 8787), process.env.HOST || '127.0.0.1', () => console.log('Companion API listening on port', server.address().port));
function stop() { server.close(() => { service.close(); process.exit(0); }); }
process.on('SIGINT', stop); process.on('SIGTERM', stop);
