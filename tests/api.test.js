const assert = require('node:assert/strict');
const test = require('node:test');

global.wx = {
  getStorageSync: () => '',
  request: ({ success }) => success({ statusCode: 200, data: { code: 0, data: { id: 'o1' } } }),
};

const api = require('../miniprogram/utils/api');

test('rejects invalid order budgets before a request', async () => {
  await assert.rejects(api.createOrder({ hospital: '医院', department: '科室', visitAt: '2026-12-01 09:00', budgetMin: 300, budgetMax: 200 }), /预算/);
});

test('rejects requests when api mode has no session', async () => {
  await assert.rejects(api.request('/orders'), /登录/);
});

test('accepts a valid order payload', () => {
  assert.equal(api.validateOrder({ hospital: '医院', department: '科室', visitAt: '2026-12-01 09:00', budgetMin: 180, budgetMax: 260, serviceItems: ['陪同挂号'] }), null);
});
