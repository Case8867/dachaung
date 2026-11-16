const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { existsSync, mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const factory = existsSync(join(__dirname, '../server/service.js')) ? require('../server/service') : {};
const directory = {
  hospitals: [{ id: 'h1', name: '核验医院', city: '北京市', departments: ['内科'] }, { id: 'h2', name: '另一医院', city: '上海市', departments: ['外科'] }],
  doctors: [{ id: 'd1', name: '测试医生', hospitalId: 'h1', department: '内科' }],
  guides: [{ id: 'g1', name: '陪诊师一', city: '北京市', hospitalIds: ['h1'], reviewStatus: 'approved' }, { id: 'g2', name: '陪诊师二', city: '北京市', hospitalIds: ['h1'], reviewStatus: 'approved' }],
  users: [{ openid: 'user-a', name: '用户甲', role: 'elder' }, { openid: 'user-b', name: '用户乙', role: 'family' }, { openid: 'guide-a', name: '陪诊师一', role: 'guide', guideId: 'g1' }, { openid: 'guide-b', name: '陪诊师二', role: 'guide', guideId: 'g2' }],
};
const order = { patientId: 'self', hospitalId: 'h1', department: '内科', doctorId: 'd1', guideId: 'g1', visitAt: '2099-12-01 09:00', serviceItems: ['陪同挂号'], budgetMin: 100, budgetMax: 200 };
async function login(s, code) { return (await s.dispatch('POST', '/auth/wechat', { code, role: 'guide' })).token; }
const options = { directory, env: {}, exchangeCode: async code => ({ openid: code }), dbPath: ':memory:' };

test('legacy elder and family accounts are exposed as one user role', async () => {
  const s = factory.createService(options);
  try {
    const elder = await s.dispatch('POST', '/auth/wechat', { code: 'user-a' });
    const family = await s.dispatch('POST', '/auth/wechat', { code: 'user-b' });
    const guide = await s.dispatch('POST', '/auth/wechat', { code: 'guide-a' });
    assert.equal(elder.role, 'user'); assert.equal(family.role, 'user'); assert.equal(guide.role, 'guide');
  } finally { s.close(); }
});

test('records remain unconfigured and grants paths have no server route', async () => {
  const s = factory.createService(options);
  try {
    const token = await login(s, 'user-a');
    assert.deepEqual(await s.dispatch('GET', '/records', {}, token), []);
    await assert.rejects(s.dispatch('POST', '/grants/grant-1/revoke', {}, token), /接口不存在/);
  } finally { s.close(); }
});

test('phone verification exchanges the WeChat code and only returns a masked number', async () => {
  const calls = [];
  const s = factory.createService({ ...options, env: { WECHAT_APP_ID: 'app-id', WECHAT_APP_SECRET: 'app-secret', PHONE_LOOKUP_SECRET: '0123456789abcdef0123456789abcdef' }, fetcher: async (url, request) => {
    calls.push({ url, request });
    if (url.includes('/cgi-bin/token')) return { ok: true, json: async () => ({ access_token: 'access-token', expires_in: 7200 }) };
    if (url.includes('/wxa/business/getuserphonenumber')) return { ok: true, json: async () => ({ errcode: 0, phone_info: { phoneNumber: '+8613800138000', purePhoneNumber: '13800138000', countryCode: '86' } }) };
    throw new Error('unexpected WeChat request');
  } });
  try {
    const token = await login(s, 'user-a');
    const result = await s.dispatch('POST', '/account/phone', { code: 'wx-phone-code' }, token);
    assert.deepEqual(result, { verified: true, maskedPhone: '+86 **** ****00' });
    assert.equal(calls.length, 2); assert.match(calls[1].url, /getuserphonenumber/);
    assert.ok(calls[1].request.body.includes('wx-phone-code'));
    assert.ok(!JSON.stringify(result).includes('13800138000'));
  } finally { s.close(); }
});

test('phone verification fails closed without its HMAC secret', async () => {
  const s = factory.createService(options);
  try {
    const token = await login(s, 'user-a');
    await assert.rejects(s.dispatch('POST', '/account/phone', { code: 'wx-phone-code' }, token), /手机号查询服务未配置/);
  } finally { s.close(); }
});

function bindingService({ clock = () => Date.now() } = {}) {
  const phoneCodes = { 'phone-a': '13800138001', 'phone-b': '13800138002' };
  const s = factory.createService({ ...options, clock, env: { WECHAT_APP_ID: 'app-id', WECHAT_APP_SECRET: 'app-secret', PHONE_LOOKUP_SECRET: '0123456789abcdef0123456789abcdef' }, fetcher: async (url, request = {}) => {
    if (url.includes('/cgi-bin/token')) return { ok: true, json: async () => ({ access_token: 'access-token', expires_in: 7200 }) };
    if (url.includes('/wxa/business/getuserphonenumber')) {
      const code = JSON.parse(request.body).code, purePhoneNumber = phoneCodes[code];
      return { ok: true, json: async () => ({ errcode: 0, phone_info: { phoneNumber: '+86' + purePhoneNumber, purePhoneNumber, countryCode: '86' } }) };
    }
    if (url.includes('/wxa/getwxacodeunlimit')) {
      const payload = JSON.parse(request.body);
      assert.ok(payload.scene.length <= 32); assert.equal(payload.page, 'pages/family/index');
      return { ok: true, headers: { get: () => 'image/png' }, arrayBuffer: async () => Uint8Array.from([137, 80, 78, 71]).buffer };
    }
    throw new Error('unexpected WeChat request');
  } });
  return s;
}
async function verifyPhone(s, token, code) { return s.dispatch('POST', '/account/phone', { code }, token); }

test('binding requests require target approval and only authorize the requester direction', async () => {
  const s = bindingService();
  try {
    const a = await login(s, 'user-a'), b = await login(s, 'user-b');
    await verifyPhone(s, a, 'phone-a'); await verifyPhone(s, b, 'phone-b');
    const found = await s.dispatch('POST', '/bindings/lookup-phone', { phone: '+8613800138002' }, a);
    assert.equal(found.id, createHash('sha256').update('user-b').digest('hex')); assert.equal(found.name, '用户乙');
    await assert.rejects(s.dispatch('POST', '/bindings/lookup-phone', { phone: '+8613800138999' }, a), /未找到已验证账号/);
    const request = await s.dispatch('POST', '/bindings', { targetId: found.id }, a);
    assert.equal(request.state, 'pending');
    assert.equal((await s.dispatch('GET', '/bindings', {}, a)).outgoing.length, 1);
    assert.equal((await s.dispatch('GET', '/bindings', {}, b)).incoming.length, 1);
    await assert.rejects(s.dispatch('POST', '/bindings/' + request.id + '/accept', {}, a), /目标用户/);
    assert.equal((await s.dispatch('POST', '/bindings/' + request.id + '/accept', {}, b)).state, 'active');
    assert.equal((await s.dispatch('GET', '/bindings', {}, a)).outgoing[0].state, 'active');
    assert.equal((await s.dispatch('GET', '/bindings', {}, b)).outgoing.length, 0);
    await assert.rejects(s.dispatch('POST', '/bindings', { targetId: found.id }, a), /已存在/);
    assert.equal((await s.dispatch('POST', '/bindings/' + request.id + '/revoke', {}, b)).state, 'revoked');
    assert.equal((await s.dispatch('GET', '/bindings', {}, a)).outgoing[0].state, 'revoked');
  } finally { s.close(); }
});

test('binding invitations generate a short QR token and can be redeemed only once before expiry', async () => {
  let now = Date.now();
  const s = bindingService({ clock: () => now });
  try {
    const a = await login(s, 'user-a'), b = await login(s, 'user-b');
    const invite = await s.dispatch('POST', '/bindings/invites', {}, b);
    assert.ok(invite.token.length <= 32); assert.equal(invite.qrBase64, Buffer.from([137, 80, 78, 71]).toString('base64'));
    assert.equal((await s.dispatch('POST', '/bindings/invites/redeem', { token: invite.token }, a)).name, '用户乙');
    await assert.rejects(s.dispatch('POST', '/bindings/invites/redeem', { token: invite.token }, a), /已使用|已过期/);
    const expired = await s.dispatch('POST', '/bindings/invites', {}, b);
    now += 16 * 60 * 1000;
    await assert.rejects(s.dispatch('POST', '/bindings/invites/redeem', { token: expired.token }, a), /已使用|已过期/);
  } finally { s.close(); }
});

test('binding lookup is rate limited and rejected requests may be submitted again', async () => {
  const s = bindingService();
  try {
    const a = await login(s, 'user-a'), b = await login(s, 'user-b');
    await verifyPhone(s, a, 'phone-a'); await verifyPhone(s, b, 'phone-b');
    const targetId = createHash('sha256').update('user-b').digest('hex');
    await assert.rejects(s.dispatch('POST', '/bindings', { targetId: createHash('sha256').update('user-a').digest('hex') }, a), /本人/);
    for (let i = 0; i < 10; i++) await s.dispatch('POST', '/bindings/lookup-phone', { phone: '+8613800138002' }, a);
    await assert.rejects(s.dispatch('POST', '/bindings/lookup-phone', { phone: '+8613800138002' }, a), /过于频繁/);
    const rejected = await s.dispatch('POST', '/bindings', { targetId }, a);
    assert.equal((await s.dispatch('POST', '/bindings/' + rejected.id + '/reject', {}, b)).state, 'rejected');
    const retried = await s.dispatch('POST', '/bindings', { targetId }, a);
    assert.equal((await s.dispatch('POST', '/bindings/' + retried.id + '/revoke', {}, a)).state, 'revoked');
  } finally { s.close(); }
});

test('only confirmed outgoing bindings authorize proxy bookings and patient names come from accounts', async () => {
  const s = bindingService();
  try {
    const a = await login(s, 'user-a'), b = await login(s, 'user-b'), outsider = await login(s, 'unrelated-user');
    const aId = createHash('sha256').update('user-a').digest('hex'), bId = createHash('sha256').update('user-b').digest('hex');
    const request = await s.dispatch('POST', '/bindings', { targetId: bId }, a);
    await s.dispatch('POST', '/bindings/' + request.id + '/accept', {}, b);
    const aPatients = await s.dispatch('GET', '/patients', {}, a), bPatients = await s.dispatch('GET', '/patients', {}, b);
    assert.deepEqual(aPatients.map(x => x.id), ['self', bId]);
    assert.deepEqual(bPatients.map(x => x.id), ['self']);
    const orderForB = await s.dispatch('POST', '/orders', { ...order, patientId: bId, patientName: '伪造姓名' }, a);
    assert.equal(orderForB.ownerId, aId); assert.equal(orderForB.patientName, '用户乙');
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, patientId: aId }, b), /服务对象/);
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, patientId: bId }, outsider), /服务对象/);
    const reverse = await s.dispatch('POST', '/bindings', { targetId: aId }, b);
    await s.dispatch('POST', '/bindings/' + reverse.id + '/accept', {}, a);
    const orderForA = await s.dispatch('POST', '/orders', { ...order, patientId: aId }, b);
    assert.equal(orderForA.ownerId, bId); assert.equal(orderForA.patientName, '用户甲');
  } finally { s.close(); }
});

test('two authenticated participants exchange persistent messages; outsiders and other guides cannot read or accept', async () => {
  assert.equal(typeof factory.createService, 'function');
  const folder = mkdtempSync(join(tmpdir(), 'companion-test-')); const dbPath = join(folder, 'service.sqlite');
  let s;
  try {
    s = factory.createService({ ...options, dbPath });
    const a = await login(s, 'user-a'), b = await login(s, 'user-b'), g = await login(s, 'guide-a'), other = await login(s, 'guide-b');
    const created = await s.dispatch('POST', '/orders', order, a);
    assert.equal(created.patientName, '用户甲');
    await assert.rejects(s.dispatch('GET', '/orders/' + created.id + '/chat', {}, b), /权限/);
    await assert.rejects(s.dispatch('POST', '/orders/' + created.id + '/accept', {}, other), /权限|预约/);
    const first = await s.dispatch('POST', '/orders/' + created.id + '/chat', { content: '请在门诊等我', clientId: 'm1' }, a);
    await s.dispatch('POST', '/orders/' + created.id + '/chat', { content: '请在门诊等我', clientId: 'm1' }, a);
    const received = await s.dispatch('GET', '/orders/' + created.id + '/chat', {}, g);
    assert.equal(received.length, 1); assert.equal(received[0].content, '请在门诊等我'); assert.equal(received[0].mine, false);
    await s.dispatch('POST', '/orders/' + created.id + '/chat', { content: '好的', clientId: 'm2' }, g);
    await s.dispatch('POST', '/orders/' + created.id + '/accept', {}, g);
    await assert.rejects(s.dispatch('POST', '/orders/' + created.id + '/accept', {}, g), /不可接单|已接单/);
    await assert.rejects(s.dispatch('POST', '/orders/' + created.id + '/chat', { content: '   ', clientId: 'm3' }, a), /内容/);
    await assert.rejects(s.dispatch('POST', '/orders/' + created.id + '/chat', { content: '冒充', clientId: 'm4' }, b), /权限/);
    s.close(); s = factory.createService({ ...options, dbPath });
    const messages = await s.dispatch('GET', '/orders/' + created.id + '/chat', {}, a);
    assert.equal(messages.length, 2); assert.equal(messages[0].id, first.id); assert.equal(messages[1].content, '好的');
  } finally { if (s) s.close(); rmSync(folder, { recursive: true, force: true }); }
});

test('server validates trusted patients, doctor/hospital linkage and does not honor client role elevation', async () => {
  assert.equal(typeof factory.createService, 'function'); const s = factory.createService(options);
  try {
    const a = await login(s, 'user-a');
    await assert.rejects(s.dispatch('GET', '/orders/available', {}, a), /陪诊师/);
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, patientId: 'user-b' }, a), /服务对象/);
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, hospitalId: 'h2' }, a), /科室|医生|陪诊师/);
    const hospitals = await s.dispatch('GET', '/directory/hospitals?city=' + encodeURIComponent('上海市'), {}, a);
    assert.equal(hospitals.length, 1); assert.equal(hospitals[0].id, 'h2');
  } finally { s.close(); }
});

test('AI fails clearly when unconfigured and accepts only bounded user/assistant messages', async () => {
  assert.equal(typeof factory.createService, 'function'); const s = factory.createService(options);
  try {
    const a = await login(s, 'user-a');
    await assert.rejects(s.dispatch('POST', '/agent/reply', { messages: [{ role: 'user', content: '如何预约' }] }, a), /未配置/);
    await assert.rejects(s.dispatch('POST', '/agent/reply', { messages: [{ role: 'system', content: '越权' }] }, a), /消息/);
  } finally { s.close(); }
  const configured = factory.createService({ ...options, env: { AI_AGENT_URL: 'https://agent.test/reply', AI_AGENT_TOKEN: 'test-token' }, fetcher: async () => ({ ok: true, json: async () => ({ reply: '请先选择医院' }) }) });
  try { const a = await login(configured, 'user-a'); assert.equal((await configured.dispatch('POST', '/agent/reply', { messages: [{ role: 'user', content: '如何预约' }] }, a)).reply, '请先选择医院');
    assert.equal((await configured.dispatch('POST', '/agent/reply', { messages: [{ role: 'assistant', content: '流程说明'.repeat(500) }, { role: 'user', content: '然后呢？' }] }, a)).reply, '请先选择医院');
  } finally { configured.close(); }
});

test('map POIs do not invent hospital departments or permit unsupported appointments', async () => {
  const s = factory.createService({ ...options, env: { TENCENT_MAP_KEY: 'test' }, fetcher: async () => ({ ok: true, json: async () => ({ status: 0, data: [{ id: 'poi1', title: '口腔专科医院', address: '测试地址', ad_info: { city: '北京市' }, location: { lat: 39.9, lng: 116.4 }, _distance: 350 }] }) }) });
  try {
    const a = await login(s, 'user-a');
    const hospitals = await s.dispatch('GET', '/directory/hospitals?city=' + encodeURIComponent('北京市') + '&latitude=39.9&longitude=116.4', {}, a);
    const poi = hospitals.find(h => h.id === 'map-poi1');
    assert.deepEqual(poi.departments, []); assert.equal(poi.distanceText, '350 米');
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, hospitalId: poi.id, department: '妇科', doctorId: '', guideId: '' }, a), /科室/);
  } finally { s.close(); }
});

test('invalid calendar dates and logged out sessions cannot create appointments', async () => {
  const s = factory.createService(options);
  try {
    const a = await login(s, 'user-a');
    await assert.rejects(s.dispatch('POST', '/orders', { ...order, visitAt: '2099-02-31 09:00' }, a), /时间/);
    await s.dispatch('POST', '/auth/logout', {}, a);
    await assert.rejects(s.dispatch('GET', '/orders', {}, a), /登录/);
  } finally { s.close(); }
});

test('map outages preserve verified hospitals for manual city selection', async () => {
  const s = factory.createService({ ...options, env: { TENCENT_MAP_KEY: 'test' }, fetcher: async () => { throw new Error('network down'); } });
  try {
    const a = await login(s, 'user-a');
    const hospitals = await s.dispatch('GET', '/directory/hospitals?city=' + encodeURIComponent('北京市'), {}, a);
    assert.equal(hospitals[0].id, 'h1'); assert.match(hospitals[0].notice, /地图/);
  } finally { s.close(); }
});

test('manual directory search matches verified city and hospital names', async () => {
  const s = factory.createService({ ...options, directory: { ...directory, hospitals: [{ ...directory.hospitals[0], name: '北京人民医院' }] } });
  try {
    const a = await login(s, 'user-a');
    const results = await s.dispatch('GET', '/directory/search?q=' + encodeURIComponent('北京人民'), {}, a);
    assert.ok(results.some(x => x.type === 'city' && x.city === '北京市'));
    assert.ok(results.some(x => x.type === 'hospital' && x.id === 'h1'));
    assert.deepEqual(await s.dispatch('GET', '/directory/search?q=' + encodeURIComponent('无匹配地点'), {}, a), []);
  } finally { s.close(); }
});
