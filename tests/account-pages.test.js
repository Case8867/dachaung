const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const config = require('../miniprogram/config');
const account = require('../miniprogram/utils/account');

test.describe('account page flows', () => {
  let previousMode, storage, app, routes, mounted, originals;
  function mount(name, options = {}) {
    const file = path.join(__dirname, '../miniprogram/pages', name, 'index.js');
    assert.ok(fs.existsSync(file), 'The login page must exist');
    let definition;
    global.Page = value => { definition = value; };
    delete require.cache[require.resolve(file)]; require(file);
    const page = { ...definition, data: structuredClone(definition.data), setData(values) { Object.assign(this.data, values); } };
    mounted.push(page);
    if (page.onLoad) page.onLoad(options);
    if (page.onShow) page.onShow();
    return page;
  }
  const event = dataset => ({ currentTarget: { dataset } });
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; storage = new Map(); routes = []; mounted = []; originals = { ...account };
    app = { globalData: { role: 'user' } }; global.getApp = () => app;
    global.wx = {
      getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, structuredClone(value)), removeStorageSync: key => storage.delete(key),
      navigateTo: options => routes.push(options.url), switchTab: options => routes.push(options.url), redirectTo: options => routes.push(options.url),
      showToast() {}, setNavigationBarTitle() {},
    };
  });
  test.afterEach(() => {
    for (const page of mounted) if (page.onUnload) page.onUnload();
    Object.assign(account, originals); config.mode = previousMode; delete global.Page;
  });

  test('My account is signed out by default and opens identity selection', () => {
    const page = mount('me');
    assert.equal(page.data.loggedIn, false);
    page.login();
    assert.equal(routes[0], '/pages/login/index');
    const template = fs.readFileSync(path.join(__dirname, '../miniprogram/pages/me/index.wxml'), 'utf8');
    assert.doesNotMatch(template, /工作台|chooseRole|微信身份登录/);
  });

  test('signed-out personal service links route through login with their return destination', () => {
    const page = mount('me');
    page.go(event({ url: '/pages/records/index' }));
    assert.equal(routes[0], '/pages/login/index?next=' + encodeURIComponent('/pages/records/index'));
  });

  test('choosing companion identity opens a readable login form without changing the account role', () => {
    const page = mount('login');
    page.chooseRole(event({ role: 'guide' }));
    assert.equal(page.data.role, 'guide');
    assert.equal(page.data.stage, 'form');
    assert.equal(page.data.method, 'sms');
    assert.equal(app.globalData.role, 'user');
  });

  test('registration confirmation must match before anything is sent', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' })); page.setMode(event({ mode: 'register' }));
    let calls = 0; account.register = async () => { calls++; };
    page.setData({ phone: '13800138000', code: '123456', requestId: 'sms-1', password: 'password-123', confirmPassword: 'different-pass' });
    await page.submit();
    assert.equal(calls, 0); assert.match(page.data.error, /两次.*密码|密码.*一致/);
  });

  test('changing login purpose clears a previously requested code and both password fields', () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' }));
    page.setData({ code: '123456', requestId: 'old-proof', password: 'secret-123', confirmPassword: 'secret-123' });
    page.setMode(event({ mode: 'register' }));
    assert.equal(page.data.code, ''); assert.equal(page.data.requestId, ''); assert.equal(page.data.password, ''); assert.equal(page.data.confirmPassword, '');
  });

  test('verification sending blocks duplicate clicks and respects server resend timing', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' })); page.setData({ phone: '13800138000' });
    let resolveCode, calls = 0;
    account.sendCode = () => { calls++; return new Promise(resolve => { resolveCode = resolve; }); };
    const pending = page.sendCode(); await page.sendCode();
    assert.equal(calls, 1);
    resolveCode({ requestId: 'sms-proof', resendAfter: 90, expiresIn: 300 }); await pending;
    assert.equal(page.data.requestId, 'sms-proof'); assert.ok(page.data.remaining >= 89);
    await page.sendCode(); assert.equal(calls, 1);
  });

  test('a pending companion registration shows review status without issuing a session', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'guide' })); page.setMode(event({ mode: 'register' }));
    page.setData({ phone: '13800138000', code: '123456', requestId: 'sms-1', password: 'password-123', confirmPassword: 'password-123' });
    account.register = async () => ({ registered: true, role: 'guide', reviewStatus: 'pending' });
    await page.submit();
    assert.equal(page.data.stage, 'result'); assert.equal(page.data.registrationPending, true);
    assert.equal(storage.get('sessionToken'), undefined); assert.equal(page.data.password, '');
  });

  test('a valid login saves server identity and returns to My account', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' }));
    page.setData({ phone: '13800138000', method: 'password', password: 'password-123' });
    account.login = async () => ({ token: 'server-session', role: 'user', user: { id: 'u-1', name: '李女士', maskedPhone: '138****8000', phoneVerified: true } });
    await page.submit();
    assert.equal(storage.get('sessionToken'), 'server-session');
    assert.equal(storage.get('sessionUser').name, '李女士');
    assert.equal(routes.at(-1), '/pages/me/index');
    assert.equal(page.data.password, '');
  });

  test('a late login result cannot create a session after the page was unloaded', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' })); page.setData({ phone: '13800138000', method: 'password', password: 'password-123' });
    let finish; account.login = () => new Promise(resolve => { finish = resolve; });
    const pending = page.submit(); page.onUnload();
    finish({ token: 'late-session', role: 'user' }); await pending;
    assert.equal(storage.get('sessionToken'), undefined); assert.equal(routes.length, 0);
  });

  test('returning from the background unlocks the form and ignores an old login result', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' }));
    page.setData({ phone: '13800138000', method: 'password', password: 'password-123' });
    let finish; account.login = () => new Promise(resolve => { finish = resolve; });
    const pending = page.submit(); page.onHide(); page.onShow();
    assert.equal(page.data.busy, false);
    finish({ token: 'background-session', role: 'user' }); await pending;
    assert.equal(storage.get('sessionToken'), undefined); assert.equal(routes.length, 0);
  });

  test('a background SMS request cannot keep the form locked or replace a newer proof', async () => {
    const page = mount('login'); page.chooseRole(event({ role: 'user' })); page.setData({ phone: '13800138000' });
    let finish; account.sendCode = () => new Promise(resolve => { finish = resolve; });
    const pending = page.sendCode(); page.onHide(); page.onShow();
    assert.equal(page.data.sending, false);
    finish({ requestId: 'background-proof', resendAfter: 60 }); await pending;
    assert.equal(page.data.requestId, ''); assert.equal(page.data.remaining, 0);
  });

  test('external login destinations are ignored', () => {
    const page = mount('login', { next: 'https://example.com/redirect' });
    assert.equal(page.returnUrl, '/pages/me/index');
  });

  test('a companion login returns to My account when the source page only serves users', async () => {
    const page = mount('login', { next: encodeURIComponent('/pages/records/index') });
    page.chooseRole(event({ role: 'guide' }));
    page.setData({ phone: '13800138000', method: 'password', password: 'password-123' });
    account.login = async () => ({ token: 'guide-session', role: 'guide' });
    await page.submit();
    assert.equal(routes.at(-1), '/pages/me/index');
  });
});
