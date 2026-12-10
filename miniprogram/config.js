// Local backend integration via WeChat DevTools.
// Run backend with: uvicorn app.main:app --host 127.0.0.1 --port 8000
// In DevTools tick "不校验合法域名" (详情 → 本地设置) so http://127.0.0.1 is allowed.
module.exports = { mode: 'api', baseUrl: 'http://127.0.0.1:8000/api/v1' };
