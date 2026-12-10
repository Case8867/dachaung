const assert = require('node:assert/strict');
const test = require('node:test');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');

test.describe('fulfillment and aftersale client', () => {
  let previousMode, sent, uploads;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; sent = []; uploads = [];
    global.wx = {
      getStorageSync: key => key === 'sessionToken' ? 'fulfil-session' : '',
      setStorageSync() {},
      request(options) {
        sent.push(options);
        options.success({ statusCode: 200, data: { code: 0, data: { ok: true } } });
      },
      uploadFile(options) {
        uploads.push(options);
        options.success({ statusCode: 200, data: JSON.stringify({ code: 0, data: { id: 'pickup-1' } }) });
      },
    };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('store maps checkin, rematch, upgrade and complaint calls to documented endpoints', async () => {
    await store.checkin('order-1', { latitude: 30.69, longitude: 111.28, accuracy: 15 });
    await store.manualCheckin('order-1', { reason: '医院内无信号' });
    await store.rematchOrder('order-1');
    await store.upgradeQuote('order-1');
    await store.payUpgrade('order-1');
    await store.createComplaint('order-1', { complaintType: 'late', description: '迟到很久' });
    await store.listComplaints('order-1');

    assert.deepEqual(sent.map(item => [item.url.split('/api/v1')[1], item.method]), [
      ['/orders/order-1/checkin', 'POST'],
      ['/orders/order-1/checkin/manual', 'POST'],
      ['/orders/order-1/rematch', 'POST'],
      ['/orders/order-1/upgrade', 'GET'],
      ['/orders/order-1/upgrade', 'POST'],
      ['/orders/order-1/complaints', 'POST'],
      ['/orders/order-1/complaints', 'GET'],
    ]);
    assert.deepEqual(sent[0].data, { latitude: 30.69, longitude: 111.28, accuracy: 15 });
    assert.deepEqual(sent[1].data, { reason: '医院内无信号' });
    assert.deepEqual(sent[5].data, { complaintType: 'late', description: '迟到很久' });
    assert.equal(sent.every(item => item.header.Authorization === 'Bearer fulfil-session'), true);
  });

  test('pickup upload posts the receipt field with an explicit pickup time', async () => {
    await store.uploadPickup('order-1', '/tmp/receipt.png', '2026-12-08 10:00');
    assert.equal(uploads.length, 1);
    const upload = uploads[0];
    assert.equal(upload.url.split('/api/v1')[1], '/orders/order-1/medication-pickup-logs');
    assert.equal(upload.name, 'receipt');
    assert.deepEqual(upload.formData, { pickupAt: '2026-12-08 10:00' });
    assert.equal(upload.header.Authorization, 'Bearer fulfil-session');
  });

  test('demo mode refuses fulfillment writes instead of faking success', async () => {
    config.mode = 'demo';
    await assert.rejects(store.checkin('demo-1', {}), /连接服务/);
    await assert.rejects(store.rematchOrder('demo-1'), /连接服务/);
    await assert.rejects(store.createComplaint('demo-1', {}), /连接服务/);
    await assert.rejects(store.uploadPickup('demo-1', '/tmp/a.png', '2026-12-08 10:00'), /连接服务/);
    assert.deepEqual(await store.listPickups('demo-1'), []);
  });
});
