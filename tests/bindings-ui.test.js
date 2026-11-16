const assert = require('node:assert/strict');
const test = require('node:test');
const config = require('../miniprogram/config');
const api = require('../miniprogram/utils/api');
const store = require('../miniprogram/utils/store');

test.describe('binding client', () => {
  let previousMode, sent;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; sent = [];
    global.wx = {
      getStorageSync: key => key === 'sessionToken' ? 'binding-session' : '',
      setStorageSync() {},
      request(options) {
        sent.push(options);
        options.success({ statusCode: 200, data: { code: 0, data: { id: 'binding-1', state: 'active', incoming: [], outgoing: [] } } });
      },
    };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('store exposes authenticated phone, binding, and invitation operations', async () => {
    await store.verifyPhoneNumber('wx-phone-code');
    await store.lookupBindingPhone('+8613800138000');
    await store.createBinding('target-user');
    await store.listBindings();
    await store.createBindingInvite();
    await store.redeemBindingInvite('short-token');
    await store.respondBinding('binding-1', 'accept');

    assert.deepEqual(sent.map(item => [item.url.split('/api/v1')[1], item.method]), [
      ['/account/phone', 'POST'], ['/bindings/lookup-phone', 'POST'], ['/bindings', 'POST'],
      ['/bindings', 'GET'], ['/bindings/invites', 'POST'], ['/bindings/invites/redeem', 'POST'],
      ['/bindings/binding-1/accept', 'POST'],
    ]);
    assert.deepEqual(sent[0].data, { code: 'wx-phone-code' });
    assert.deepEqual(sent[1].data, { phone: '+8613800138000' });
    assert.deepEqual(sent[2].data, { targetId: 'target-user' });
    assert.equal(sent.every(item => item.header.Authorization === 'Bearer binding-session'), true);
  });

  test('rejects unsupported binding actions before sending a request', async () => {
    await assert.rejects(store.respondBinding('binding-1', 'share-record'), /绑定操作无效/);
    assert.equal(sent.length, 0);
  });
});
