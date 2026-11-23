const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const config = require('../miniprogram/config');
const api = require('../miniprogram/utils/api');

test.describe('phone account authentication', () => {
  let previousMode, storage, app, account, sent;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'demo';
    storage = new Map(); sent = []; app = { globalData: { role: 'user' } };
    global.getApp = () => app;
    global.wx = {
      getStorageSync: key => storage.get(key),
      setStorageSync: (key, value) => storage.set(key, structuredClone(value)),
      removeStorageSync: key => storage.delete(key),
      request(options) { sent.push(options); options.success({ statusCode: 200, data: { code: 0, data: { ok: true } } }); },
    };
    const file = path.join(__dirname, '../miniprogram/utils/account.js');
    if (fs.existsSync(file)) { delete require.cache[require.resolve(file)]; account = require(file); }
    else account = {};
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('the four new account endpoints are anonymous and preserve their explicit purpose and role', async () => {
    assert.equal(typeof api.sendAuthCode, 'function');
    await api.sendAuthCode({ phone: '13800138000', role: 'user', purpose: 'register' });
    await api.registerAccount({ phone: '13800138000', role: 'user', code: '123456', requestId: 'sms-1', password: 'password-123' });
    await api.loginAccount({ phone: '13800138000', role: 'guide', method: 'password', password: 'password-123' });
    await api.resetAccountPassword({ phone: '13800138000', role: 'user', code: '654321', requestId: 'sms-2', password: 'new-password' });
    assert.deepEqual(sent.map(item => item.url.split('/api/v1')[1]), ['/auth/sms-code', '/auth/register', '/auth/login', '/auth/password/reset']);
    assert.ok(sent.every(item => item.method === 'POST' && !item.header.Authorization));
    assert.equal(sent[0].data.purpose, 'register');
    assert.equal(sent[2].data.role, 'guide');
  });

  test('invalid phone and password are rejected before account requests', async () => {
    assert.equal(typeof account.register, 'function');
    config.mode = 'api';
    await assert.rejects(account.sendCode({ phone: '123', role: 'user', purpose: 'login' }), /手机号/);
    await assert.rejects(account.register({ phone: '13800138000', role: 'user', password: '123', code: '123456', requestId: 'r1' }), /密码/);
    assert.equal(sent.length, 0);
  });

  test('unregistered demo accounts cannot sign in and invalid role cannot be requested', async () => {
    assert.equal(typeof account.login, 'function');
    await assert.rejects(account.login({ phone: '13800138000', role: 'user', method: 'password', password: 'password-123' }), /注册/);
    await assert.rejects(account.sendCode({ phone: '13800138000', role: 'admin', purpose: 'register' }), /身份/);
  });

  test('demo registration verifies a one-use code and password login actually checks the password', async () => {
    assert.equal(typeof account.sendCode, 'function');
    const proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'register' });
    const body = { phone: '13800138000', role: 'user', password: 'password-123', requestId: proof.requestId, code: proof.demoCode };
    await account.register(body);
    await assert.rejects(account.register(body), /验证码|注册/);
    await assert.rejects(account.login({ ...body, method: 'password', password: 'wrong-password' }), /密码/);
    const session = await account.login({ ...body, method: 'password' });
    assert.equal(session.role, 'user');
    assert.ok(session.token);
    assert.equal(session.user.phoneVerified, true);
    assert.equal(JSON.stringify([...storage]).includes('password-123'), false);
  });

  test('verification codes cannot cross phone, role or purpose boundaries', async () => {
    assert.equal(typeof account.sendCode, 'function');
    const proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'register' });
    const body = { phone: '13900139000', role: 'user', password: 'password-123', requestId: proof.requestId, code: proof.demoCode };
    await assert.rejects(account.register(body), /验证码/);
    await assert.rejects(account.resetPassword({ ...body, phone: '13800138000' }), /验证码/);
  });

  test('a new SMS proof logs into an existing account but cannot select a different role', async () => {
    assert.equal(typeof account.sendCode, 'function');
    let proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'register' });
    await account.register({ phone: '13800138000', role: 'user', password: 'password-123', requestId: proof.requestId, code: proof.demoCode });
    await assert.rejects(account.login({ phone: '13800138000', role: 'guide', method: 'password', password: 'password-123' }), /身份/);
    proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'login' });
    const session = await account.login({ phone: '13800138000', role: 'user', method: 'sms', code: proof.demoCode, requestId: proof.requestId });
    assert.equal(session.role, 'user');
  });

  test('password reset requires its own proof and invalidates the old password', async () => {
    assert.equal(typeof account.resetPassword, 'function');
    let proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'register' });
    await account.register({ phone: '13800138000', role: 'user', password: 'password-123', requestId: proof.requestId, code: proof.demoCode });
    proof = await account.sendCode({ phone: '13800138000', role: 'user', purpose: 'reset' });
    await account.resetPassword({ phone: '13800138000', role: 'user', password: 'new-password', requestId: proof.requestId, code: proof.demoCode });
    await assert.rejects(account.login({ phone: '13800138000', role: 'user', method: 'password', password: 'password-123' }), /密码/);
    assert.ok((await account.login({ phone: '13800138000', role: 'user', method: 'password', password: 'new-password' })).token);
  });

  test('session changes reject a wrong role and clear the previous account phone and assistant caches', () => {
    assert.equal(typeof account.saveSession, 'function');
    storage.set('sessionToken', 'old-session-token'); storage.set('verifiedPhone', 'old-phone');
    storage.set('agentHistory-session-ession-token', ['private']);
    assert.throws(() => account.saveSession({ token: 'wrong', role: 'guide' }, 'user'), /身份/);
    assert.equal(storage.get('sessionToken'), 'old-session-token');
    account.saveSession({ token: 'new-token', role: 'user', user: { id: 'usr-1', name: '用户', phoneVerified: true, maskedPhone: '138****8000' } }, 'user');
    assert.equal(storage.get('verifiedPhone'), '138****8000');
    assert.equal(storage.get('agentHistory-session-ession-token'), undefined);
    assert.equal(app.globalData.role, 'user');
    account.clearSession();
    assert.equal(storage.get('verifiedPhone'), undefined);
    assert.equal(storage.get('sessionUser'), undefined);
    assert.equal(storage.get('sessionToken'), undefined);
  });

  test('API mode uses the backend and never accepts a local demo account as fallback', async () => {
    assert.equal(typeof account.login, 'function');
    config.mode = 'api';
    global.wx.request = options => { sent.push(options); options.success({ statusCode: 404, data: { code: 404, message: '账号不存在，请先注册' } }); };
    await assert.rejects(account.login({ phone: '13800138000', role: 'user', method: 'password', password: 'password-123' }), /先注册/);
    assert.equal(sent.length, 1);
    assert.equal(storage.get('sessionToken'), undefined);
  });

  test('an expired logout response still clears the local account and phone display', async () => {
    config.mode = 'api'; storage.set('sessionToken', 'expired-token'); storage.set('verifiedPhone', '138****8000');
    global.wx.request = options => options.success({ statusCode: 401, data: { code: 401, message: '登录已过期' } });
    await account.logout();
    assert.equal(storage.get('sessionToken'), undefined); assert.equal(storage.get('verifiedPhone'), undefined);
  });

  test('a failed logout preserves the current account so the user can retry', async () => {
    config.mode = 'api'; storage.set('sessionToken', 'valid-token');
    global.wx.request = options => options.success({ statusCode: 500, data: { code: 500, message: '退出暂未完成' } });
    await assert.rejects(account.logout(), /退出暂未完成/);
    assert.equal(storage.get('sessionToken'), 'valid-token');
  });
});
