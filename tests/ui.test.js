const test = require('node:test');
const assert = require('node:assert/strict');
const ui = require('../miniprogram/utils/ui');
const config = require('../miniprogram/config');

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
