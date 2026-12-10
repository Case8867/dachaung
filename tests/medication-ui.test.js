const assert = require('node:assert/strict');
const test = require('node:test');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');

test.describe('medication and report client', () => {
  let previousMode, sent;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; sent = [];
    global.wx = {
      getStorageSync: key => key === 'sessionToken' ? 'med-session' : '',
      setStorageSync() {},
      request(options) {
        sent.push(options);
        options.success({ statusCode: 200, data: { code: 0, data: { id: 'x' } } });
      },
    };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('medication, task and report calls map to documented endpoints', async () => {
    await store.listMedicationPlans('patient_1');
    await store.createMedicationPlan('patient_1', { items: [{ drugName: '二甲双胍', times: ['08:00'] }] });
    await store.listMedicationTasks('patient_1', '2026-12-08');
    await store.confirmMedicationTaken('task_1');
    await store.listDailyReports('patient_1');
    await store.listRiskEvents('patient_1');
    await store.ackRiskEvent('patient_1', 'risk_1');

    assert.deepEqual(sent.map(item => [item.url.split('/api/v1')[1], item.method]), [
      ['/patients/patient_1/medication-plans', 'GET'],
      ['/patients/patient_1/medication-plans', 'POST'],
      ['/patients/patient_1/medication-tasks', 'GET'],
      ['/medication-tasks/task_1/confirm-taken', 'POST'],
      ['/patients/patient_1/daily-reports', 'GET'],
      ['/patients/patient_1/risk-events', 'GET'],
      ['/patients/patient_1/risk-events/risk_1/ack', 'POST'],
    ]);
    assert.deepEqual(sent[2].data, { day: '2026-12-08' });
    assert.equal(sent[1].data.items[0].drugName, '二甲双胍');
  });

  test('demo mode refuses medication writes instead of faking success', async () => {
    config.mode = 'demo';
    await assert.rejects(store.createMedicationPlan('patient_1', {}), /连接服务/);
    await assert.rejects(store.confirmMedicationTaken('task_1'), /连接服务/);
    assert.deepEqual(await store.listMedicationTasks('patient_1'), []);
    assert.deepEqual(await store.listDailyReports('patient_1'), []);
  });
});
