class ServiceError extends Error { constructor(status, message) { super(message); this.status = status; } }
function check(condition, message, status = 422) { if (!condition) throw new ServiceError(status, message); }
function point(data) { const latitude = Number(data.latitude), longitude = Number(data.longitude); check(data.latitude !== undefined && data.longitude !== undefined && Number.isFinite(latitude) && Number.isFinite(longitude) && Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180, '定位坐标无效'); return { latitude, longitude }; }
function providers(env, fetcher) {
  let accessToken = '', accessTokenExpires = 0;
  async function json(url, options = {}) {
    try { const response = await fetcher(url, { ...options, signal: AbortSignal.timeout(30000) }); if (!response.ok) throw new Error('upstream'); return await response.json(); }
    catch { throw new ServiceError(502, '上游服务连接失败，请稍后重试'); }
  }
  async function map(path, data) {
    check(env.TENCENT_MAP_KEY, '地图服务未配置，请手动选择城市', 503);
    const result = await json('https://apis.map.qq.com/ws/' + path + '/v1/?' + new URLSearchParams({ ...data, key: env.TENCENT_MAP_KEY }));
    check(result.status === 0, '地图服务暂不可用，请手动选择城市', 502); return result;
  }
  async function wechatAccessToken() {
    check(env.WECHAT_APP_ID && env.WECHAT_APP_SECRET, '微信服务未配置', 503);
    if (accessToken && accessTokenExpires > Date.now() + 30000) return accessToken;
    const result = await json('https://api.weixin.qq.com/cgi-bin/token?' + new URLSearchParams({ grant_type: 'client_credential', appid: env.WECHAT_APP_ID, secret: env.WECHAT_APP_SECRET }));
    check(result.access_token && !result.errcode, '微信服务暂不可用', 503);
    accessToken = result.access_token;
    accessTokenExpires = Date.now() + Math.max(60, Number(result.expires_in) || 7200) * 1000;
    return accessToken;
  }
  async function wechatJson(path, body) {
    const token = await wechatAccessToken();
    const result = await json('https://api.weixin.qq.com/' + path + '?access_token=' + encodeURIComponent(token), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    check(!result.errcode, result.errmsg || '微信服务暂不可用', 502);
    return result;
  }
  return {
    async exchangeCode(code) {
      check(env.WECHAT_APP_ID && env.WECHAT_APP_SECRET, '微信登录服务未配置', 503);
      const result = await json('https://api.weixin.qq.com/sns/jscode2session?' + new URLSearchParams({ appid: env.WECHAT_APP_ID, secret: env.WECHAT_APP_SECRET, js_code: code, grant_type: 'authorization_code' }));
      check(result.openid && !result.errcode, '微信登录失败，请重新登录', 401); return { openid: result.openid };
    },
    async exchangePhoneCode(code) {
      check(typeof code === 'string' && code.trim() && code.length <= 256, '手机号验证凭证无效');
      const result = await wechatJson('wxa/business/getuserphonenumber', { code });
      const info = result.phone_info || {};
      const countryCode = String(info.countryCode || '').replace(/\D/g, '');
      const purePhoneNumber = String(info.purePhoneNumber || '').replace(/\D/g, '');
      check(countryCode && purePhoneNumber.length >= 6 && purePhoneNumber.length <= 15, '微信未返回有效手机号', 502);
      return { phone: '+' + countryCode + purePhoneNumber, countryCode, purePhoneNumber };
    },
    async generateMiniProgramCode(scene, page = 'pages/family/index') {
      check(typeof scene === 'string' && scene.length > 0 && scene.length <= 32, '邀请码长度无效');
      check(typeof page === 'string' && /^pages\/[a-z0-9-]+\/index$/.test(page), '绑定页面配置无效', 503);
      const token = await wechatAccessToken();
      const url = 'https://api.weixin.qq.com/wxa/getwxacodeunlimit?access_token=' + encodeURIComponent(token);
      let response;
      try { response = await fetcher(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scene, page, check_path: false, width: 430 }), signal: AbortSignal.timeout(30000) }); }
      catch { throw new ServiceError(502, '微信二维码生成失败'); }
      check(response.ok, '微信二维码生成失败', 502);
      const contentType = response.headers && response.headers.get('content-type') || '';
      if (contentType.includes('application/json')) {
        const error = await response.json(); throw new ServiceError(502, error.errmsg || '微信二维码生成失败');
      }
      const bytes = Buffer.from(await response.arrayBuffer());
      check(bytes.length > 0 && bytes.length <= 1024 * 1024, '微信二维码数据无效', 502);
      return bytes;
    },
    async reverse(data) { const p = point(data); const result = await map('geocoder', { location: p.latitude + ',' + p.longitude }); const address = result.result && result.result.address_component; check(address && address.city, '未能识别城市，请手动选择', 502); return { city: address.city, district: address.district || '' }; },
    async hospitals(data) {
      let boundary;
      if (data.latitude !== undefined && data.longitude !== undefined) { const p = point(data); boundary = 'nearby(' + p.latitude + ',' + p.longitude + ',10000)'; }
      else boundary = 'region(' + data.city + ',0)';
      const result = await map('place/search', { keyword: '医院', boundary, page_size: '20', ...(data.latitude !== undefined ? { orderby: '_distance' } : {}) });
      return (result.data || []).map(h => ({ id: 'map-' + h.id, name: h.title, city: (h.ad_info && h.ad_info.city) || data.city, address: h.address, latitude: h.location.lat, longitude: h.location.lng, departments: [], source: 'tencent', ...(Number.isFinite(h._distance) && data.latitude !== undefined ? { distanceText: h._distance < 1000 ? Math.round(h._distance) + ' 米' : (h._distance / 1000).toFixed(1) + ' 公里' } : {}) }));
    },
    async agent(messages) {
      check(env.AI_AGENT_URL, 'AI 智能体服务未配置，请稍后再试', 503);
      let url; try { url = new URL(env.AI_AGENT_URL); } catch { throw new ServiceError(503, 'AI 服务地址配置无效'); }
      check(url.protocol === 'https:', 'AI 服务地址必须使用 HTTPS', 503);
      const result = await json(url.href, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(env.AI_AGENT_TOKEN ? { Authorization: 'Bearer ' + env.AI_AGENT_TOKEN } : {}) }, body: JSON.stringify({ messages: [{ role: 'system', content: '你是安程医伴的就医流程助手。帮助就诊准备、医院科室选择和陪诊流程。不得作诊断、开药、编造号源或宣称已经下单；不要索取身份证号。紧急症状建议立即联系当地急救服务。' }, ...messages] }) });
      check(typeof result.reply === 'string' && result.reply.trim() && result.reply.length <= 16000, '智能体返回内容无效，请重试', 502);
      return { reply: result.reply.trim(), demo: false };
    },
  };
}
module.exports = { providers, check, ServiceError, point };
