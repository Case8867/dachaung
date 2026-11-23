const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ui = require('../miniprogram/utils/ui');
const config = require('../miniprogram/config');

test('startup restores a signed-in role and ignores standalone legacy role switches', () => {
  const storage = new Map();
  let definition;
  const wx = {
    getStorageSync: key => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
  };
  const source = fs.readFileSync(path.join(__dirname, '..', 'miniprogram', 'app.js'), 'utf8');
  vm.runInNewContext(source, {
    App: value => { definition = value; },
    wx,
    require: () => ({ mode: 'demo' }),
  });
  for (const legacyRole of ['elder', 'family']) {
    storage.set('demoRole', legacyRole);
    definition.globalData.role = 'user';
    definition.onLaunch();
    assert.equal(definition.globalData.role, 'user');
    assert.equal(storage.get('demoRole'), 'user');
  }
  storage.set('demoRole', 'guide');
  definition.onLaunch();
  assert.equal(definition.globalData.role, 'user');
  storage.set('sessionToken', 'demo-auth-existing');
  storage.set('sessionRole', 'guide');
  definition.onLaunch();
  assert.equal(definition.globalData.role, 'guide');
  storage.set('sessionToken', 'production-token');
  definition.onLaunch();
  assert.equal(definition.globalData.role, 'user');
});

test('user-facing pages do not expose record sharing or local-demo annotations', () => {
  const pagesRoot = path.join(__dirname, '..', 'miniprogram', 'pages');
  const files = [];
  function collect(dir) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const fullPath = path.join(dir, entry.name);
      if (entry.isDirectory()) collect(fullPath);
      else if (entry.name.endsWith('.wxml')) files.push(fullPath);
    }
  }
  collect(pagesRoot);
  const pageText = files.map(file => fs.readFileSync(file, 'utf8')).join('\n');
  assert.doesNotMatch(pageText, /本机模拟|仅本机/);
  const home = fs.readFileSync(path.join(pagesRoot, 'home', 'index.wxml'), 'utf8');
  const me = fs.readFileSync(path.join(pagesRoot, 'me', 'index.wxml'), 'utf8');
  assert.doesNotMatch(home, /role===['"]family|安心陪诊/);
  assert.doesNotMatch(me, /长者|家属|演示身份/);
  assert.doesNotMatch(me, /工作台|chooseRole/);
  const login = fs.readFileSync(path.join(pagesRoot, 'login', 'index.wxml'), 'utf8');
  assert.match(login, /data-role="user"/);
  assert.match(login, /data-role="guide"/);
  assert.match(fs.readFileSync(path.join(__dirname, '..', 'miniprogram', 'app.json'), 'utf8'), /安程医伴/);
  assert.doesNotMatch(fs.readFileSync(path.join(pagesRoot, 'record-detail', 'index.wxml'), 'utf8'), /share|分享/);
  assert.doesNotMatch(fs.readFileSync(path.join(__dirname, '..', 'miniprogram', 'app.json'), 'utf8'), /pages\/share\/index/);
});

test.describe('page loading', () => {
  let mode;
  test.beforeEach(() => { mode = config.mode; config.mode = 'api'; global.wx = { getStorageSync: () => 'session-A' }; });
  test.afterEach(() => { config.mode = mode; });
  test('a slower older request cannot replace the newest page data', async () => {
    const page = { data: {}, setData(values) { Object.assign(this.data, values); } };
    let oldResolve;
    ui.load(page, 'orders', () => new Promise(resolve => { oldResolve = resolve; }));
    ui.load(page, 'orders', async () => [{ id: 'new' }]);
    await new Promise(resolve => setImmediate(resolve));
    oldResolve([{ id: 'old' }]); await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(page.data.orders, [{ id: 'new' }]);
  });
  test('old account results do not populate a page after sign-in changes', async () => {
    const page = { data: {}, setData(values) { Object.assign(this.data, values); } };
    let finish;
    ui.load(page, 'orders', () => new Promise(resolve => { finish = resolve; }));
    global.wx.getStorageSync = () => 'session-B';
    finish([{ patientName: '用户甲' }]); await new Promise(resolve => setImmediate(resolve));
    assert.equal(page.data.orders, undefined);
  });
});
