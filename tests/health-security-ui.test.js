const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');

function loadPage(name) {
  const file = path.join(__dirname, '../miniprogram/pages', name, 'index.js');
  assert.ok(fs.existsSync(file), `${name} page must exist`);
  let definition;
  global.Page = value => { definition = value; };
  delete require.cache[require.resolve(file)];
  require(file);
  return { ...definition, data: structuredClone(definition.data), setData(values) { Object.assign(this.data, values); } };
}

test.describe('health security UI', () => {
  const originals = { ...store };
  let previousMode;

  test.beforeEach(() => {
    previousMode = config.mode;
    config.mode = 'api';
    global.wx = { getStorageSync: () => 'token', showToast() {}, showModal() {}, setNavigationBarTitle() {}, chooseMedia() {} };
  });

  test.afterEach(() => {
    Object.assign(store, originals);
    config.mode = previousMode;
    delete global.Page;
  });

  test('records page switches to an authorized patient and queries that patient', async () => {
    let requested = '';
    store.listPatients = async () => [
      { id: 'p_self', name: '本人', isSelf: true, permissions: [] },
      { id: 'p_family', name: '母亲', isSelf: false, permissions: ['FAMILY_HEALTH_VIEW'] },
    ];
    store.patientRecords = async id => { requested = id; return []; };
    store.listPendingRecords = async () => [];

    const page = loadPage('records');
    await page.initPatients();
    assert.equal(page.data.patientId, 'p_self');
    assert.equal(page.data.patients.length, 2);

    page.switchPatient({ currentTarget: { dataset: { id: 'p_family' } } });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(page.data.patientId, 'p_family');
    assert.equal(page.data.patientLabel, '母亲');
    assert.equal(requested, 'p_family');
  });

  test('family grant submits an expiry when a limited period is chosen', async () => {
    let payload = null;
    store.grantAuthorization = async (patientId, body) => { payload = { patientId, body }; };
    store.listAuthorizations = async () => [];

    const page = loadPage('family');
    page.data.authPatients = [{ id: 'p_self', name: '本人', isSelf: true }];
    page.data.outgoing = [{ state: 'active', userId: 'u_family', name: '母亲' }];
    page.data.busy = false;
    const queue = [
      { state: 'active', userId: 'u_family', label: '母亲' },
      { code: 'FAMILY_HEALTH_VIEW', label: '健康信息查看' },
      { id: 30, label: '30 天后到期' },
    ];
    page.pick = async () => queue.shift();
    page.loadAuthorizations = () => {};

    await page.grantAuthorization();
    assert.equal(payload.patientId, 'p_self');
    assert.equal(payload.body.permissionCode, 'FAMILY_HEALTH_VIEW');
    assert.match(payload.body.expiresAt, /^\d{4}-\d{2}-\d{2}$/);
  });
});
