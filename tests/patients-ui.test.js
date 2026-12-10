const assert = require('node:assert/strict');
const test = require('node:test');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');

test.describe('patient and authorization client', () => {
  let previousMode, sent;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; sent = [];
    global.wx = {
      getStorageSync: key => key === 'sessionToken' ? 'patient-session' : '',
      setStorageSync() {},
      request(options) {
        sent.push(options);
        options.success({ statusCode: 200, data: { code: 0, data: { id: 'patient_x', name: '张阿姨' } } });
      },
    };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('store maps patient and authorization calls to the documented endpoints', async () => {
    await store.listPatients();
    await store.createPatient({ displayName: '张阿姨', relationToOwner: '母亲' });
    await store.getPatient('patient_x');
    await store.listAuthorizations('patient_x');
    await store.grantAuthorization('patient_x', { granteeUserId: 'usr_family', permissionCode: 'FAMILY_ORDER_CREATE' });
    await store.revokeAuthorization('patient_x', 'auth_1');
    await store.recommendHospitals({ department: '心内科', city: '北京市' });

    assert.deepEqual(sent.map(item => [item.url.split('/api/v1')[1], item.method]), [
      ['/patients', 'GET'],
      ['/patients', 'POST'],
      ['/patients/patient_x', 'GET'],
      ['/patients/patient_x/authorizations', 'GET'],
      ['/patients/patient_x/authorizations', 'POST'],
      ['/patients/patient_x/authorizations/auth_1', 'DELETE'],
      ['/hospitals/recommendations', 'GET'],
    ]);
    assert.deepEqual(sent[1].data, { displayName: '张阿姨', relationToOwner: '母亲' });
    assert.deepEqual(sent[4].data, {
      granteeUserId: 'usr_family',
      permissionCode: 'FAMILY_ORDER_CREATE',
    });
    assert.equal(sent.every(item => item.header.Authorization === 'Bearer patient-session'), true);
  });

  test('demo mode refuses account-scoped patient writes instead of faking success', async () => {
    config.mode = 'demo';
    await assert.rejects(store.createPatient({ displayName: '张阿姨' }), /连接服务/);
    await assert.rejects(store.grantAuthorization('patient_x', {}), /连接服务/);
    const patients = await store.listPatients();
    assert.deepEqual(patients.map(item => item.id), ['self']);
  });
});
