const test = require('node:test');
const assert = require('node:assert/strict');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');
const api = require('../miniprogram/utils/api');

test.describe('order meeting and telephone coordination', () => {
  let storage, previousMode;
  const appointment = extra => ({ patientId: 'patient_self', packageId: 'pkg_normal', hospitalId: 'hospital_pumch_bj', hospital: '示例医院', department: '内科', visitAt: '2026-12-01 09:00', serviceItems: ['陪同挂号'], ...extra });
  const pay = async (orderId) => { storage.set('demoRole', 'user'); await store.payOrder(orderId); };
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'demo'; storage = new Map([['demoRole', 'user'], ['sessionToken', 'test-session']]);
    global.wx = { getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, structuredClone(value)) };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('custom meeting places reject blank and excessively long details before order creation', async () => {
    await assert.rejects(store.createOrder(appointment({ meeting: { type: 'custom', detail: '   ' } })), /地点/);
    await assert.rejects(store.createOrder(appointment({ meeting: { type: 'main_entrance', detail: '字'.repeat(121) } })), /地点/);
  });

  test('creation normalizes meeting text and starts with the creator confirmation', async () => {
    const created = await store.createOrder(appointment({ meeting: { type: 'outpatient_lobby', detail: ' 一层服务台旁 ' } }));
    const saved = await store.getOrder(created.id);
    assert.equal(saved.meeting.detail, '一层服务台旁');
    assert.equal(saved.meeting.revision, 1);
    assert.deepEqual(saved.meeting.confirmedBy, ['user']);
    assert.equal(saved.permissions.canEditMeeting, true);
    assert.equal(saved.permissions.canCall, false);
  });

  test('both participants can confirm a location and a change resets the other confirmation', async () => {
    assert.equal(typeof store.confirmMeeting, 'function');
    const order = await store.createOrder(appointment({ meeting: { type: 'main_entrance', detail: '东侧服务台' } }));
    storage.set('demoRole', 'guide'); await store.acceptOrder(order.id);
    await pay(order.id);
    storage.set('demoRole', 'guide');
    let updated = await store.confirmMeeting(order.id, 1);
    assert.deepEqual(updated.meeting.confirmedBy, ['user', 'guide']);
    updated = await store.updateMeeting(order.id, { type: 'custom', detail: '门诊二楼电梯旁', expectedRevision: 1 });
    assert.equal(updated.meeting.revision, 2);
    assert.deepEqual(updated.meeting.confirmedBy, ['guide']);
    storage.set('demoRole', 'user');
    assert.equal((await store.getOrder(order.id)).permissions.canConfirmMeeting, true);
    await assert.rejects(store.confirmMeeting(order.id, 1), /更新/);
    updated = await store.confirmMeeting(order.id, 2);
    assert.deepEqual(updated.meeting.confirmedBy, ['guide', 'user']);
    assert.equal(updated.permissions.canConfirmMeeting, false);
  });

  test('stale edits cannot overwrite a newer meeting and ended orders cannot be edited', async () => {
    assert.equal(typeof store.updateMeeting, 'function');
    const order = await store.createOrder(appointment({ meeting: { type: 'main_entrance', detail: '' } }));
    await store.updateMeeting(order.id, { type: 'custom', detail: '服务台旁', expectedRevision: 1 });
    await assert.rejects(store.updateMeeting(order.id, { type: 'main_entrance', detail: '', expectedRevision: 1 }), /更新/);
    assert.equal((await store.getOrder(order.id)).meeting.detail, '服务台旁');
    await store.cancelOrder(order.id);
    await assert.rejects(store.updateMeeting(order.id, { type: 'main_entrance', detail: '', expectedRevision: 2 }), /不可/);
    assert.equal((await store.getOrder(order.id)).permissions.canCall, false);
  });

  test('saving an unchanged normalized meeting preserves both confirmations and its revision', async () => {
    const created = await store.createOrder(appointment({ meeting: { type: 'outpatient_lobby', detail: '一层服务台旁' } }));
    storage.set('demoRole', 'guide'); await store.acceptOrder(created.id);
    await pay(created.id);
    storage.set('demoRole', 'guide'); await store.confirmMeeting(created.id, 1);
    storage.set('demoRole', 'user');
    const unchanged = await store.updateMeeting(created.id, { type: 'outpatient_lobby', detail: ' 一层服务台旁 ', expectedRevision: 1 });
    assert.equal(unchanged.meeting.revision, 1); assert.deepEqual(unchanged.meeting.confirmedBy, ['user', 'guide']);
    assert.equal(unchanged.events.filter(event => event.title === '见面地点已更新').length, 0);
  });

  test('unassigned guides cannot see or change private meeting data in public demand', async () => {
    const order = await store.createOrder(appointment({ meeting: { type: 'custom', detail: '私人约定地点' } }));
    storage.set('demoRole', 'guide');
    const visible = await store.getOrder(order.id);
    assert.equal(visible.meeting, undefined);
    assert.equal(visible.patientName, undefined);
    assert.equal(visible.permissions && visible.permissions.canCall, undefined);
    assert.equal(typeof store.updateMeeting, 'function');
    await assert.rejects(store.updateMeeting(order.id, { type: 'main_entrance', detail: '', expectedRevision: 1 }), /权限/);
  });

  test('telephone contact follows the active order counterpart and never uses the patient', async () => {
    assert.equal(typeof store.getOrderContact, 'function');
    const order = await store.createOrder(appointment({ patientName: '代预约的母亲', guideId: 'guide-demo' }));
    await assert.rejects(store.getOrderContact(order.id), /接单/);
    storage.set('demoRole', 'guide'); await store.acceptOrder(order.id);
    await pay(order.id);
    storage.set('demoRole', 'guide');
    const customer = await store.getOrderContact(order.id);
    assert.equal(customer.role, 'user'); assert.notEqual(customer.name, '代预约的母亲');
    assert.equal(customer.demo, true); assert.equal(customer.phoneNumber, undefined);
    storage.set('demoRole', 'user');
    assert.equal((await store.getOrderContact(order.id)).role, 'guide');
    await store.cancelOrder(order.id);
    await assert.rejects(store.getOrderContact(order.id), /接单|结束/);
  });

  test('api coordination uses dedicated routes and propagates failures without local success', async () => {
    assert.equal(typeof store.updateMeeting, 'function');
    config.mode = 'api'; const sent = [];
    global.wx.request = options => { sent.push(options); options.success({ statusCode: 404, data: { code: 404, message: '接口尚未开放' } }); };
    await assert.rejects(store.updateMeeting('private/id', { type: 'custom', detail: '电梯旁', expectedRevision: 2 }), /尚未开放/);
    await assert.rejects(store.confirmMeeting('private/id', 2), /尚未开放/);
    await assert.rejects(store.getOrderContact('private/id'), /尚未开放/);
    assert.deepEqual(sent.map(x => [x.method, new URL(x.url).pathname]), [
      ['PUT', '/api/v1/orders/private%2Fid/meeting'],
      ['POST', '/api/v1/orders/private%2Fid/meeting/confirm'],
      ['GET', '/api/v1/orders/private%2Fid/contact'],
    ]);
    assert.deepEqual(sent[0].data, { type: 'custom', detail: '电梯旁', expectedRevision: 2 });
    assert.deepEqual(sent[1].data, { expectedRevision: 2 });
    assert.equal(storage.has('demoData'), false);
  });
});
