const assert = require('node:assert/strict');
const test = require('node:test');
test.describe('api', () => {

test.beforeEach(() => { global.wx = {
  getStorageSync: () => '',
  request: ({ success }) => success({ statusCode: 200, data: { code: 0, data: { id: 'o1' } } }),
}; });

const api = require('../miniprogram/utils/api');

function payload(overrides) {
  return {
    patientId: 'patient_self',
    packageId: 'pkg_normal',
    hospitalId: 'hospital_pumch_bj',
    department: '心内科',
    visitAt: '2026-12-01 09:00',
    serviceItems: ['约定地点见面'],
    ...overrides,
  };
}

test('record grant methods are not exposed by the client API', () => {
  assert.equal('createGrant' in api, false);
  assert.equal('revokeGrant' in api, false);
});

test('rejects an order without a service package before a request', async () => {
  await assert.rejects(api.createOrder(payload({ packageId: '' })), /套餐/);
});

test('rejects an order without a patient before a request', async () => {
  await assert.rejects(api.createOrder(payload({ patientId: '' })), /服务对象/);
});

test('rejects a meeting time on a different day', async () => {
  await assert.rejects(
    api.createOrder(payload({ expectedMeetTime: '2026-12-02 09:00' })),
    /约定见面时间/
  );
});

test('rejects requests when api mode has no session', async () => {
  await assert.rejects(api.request('/orders'), /登录/);
});

test('accepts a valid order payload', () => {
  assert.equal(api.validateOrder(payload()), null);
});

test('in-flight private responses from a previous login are rejected', async () => {
  let token = 'session-A', finish;
  global.wx = { getStorageSync: () => token, request: options => { finish = options.success; } };
  const pending = api.request('/orders'); token = 'session-B';
  finish({ statusCode: 200, data: { code: 0, data: [{ patientName: '用户甲' }] } });
  await assert.rejects(pending, /登录状态/);
});

test('directory search sends the search term through the authenticated search endpoint', async () => {
  let sent;
  global.wx = { getStorageSync: () => 'session-search', request: options => { sent = options; options.success({ statusCode: 200, data: { code: 0, data: [] } }); } };
  assert.deepEqual(await api.searchDirectory('上海人民医院'), []);
  assert.match(sent.url, /\/directory\/search$/);
  assert.deepEqual(sent.data, { q: '上海人民医院' });
  assert.equal(sent.header.Authorization, 'Bearer session-search');
});

});
