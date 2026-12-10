const test = require('node:test');
const assert = require('node:assert/strict');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');
function mount(file, kind = 'Page') {
  let definition; global[kind] = value => { definition = value; };
  const target = require.resolve('../miniprogram/' + file); delete require.cache[target]; require(target); delete global[kind];
  return { ...definition, ...definition.methods, data: structuredClone(definition.data || {}), properties: {},
    setData(values) { for (const [key, value] of Object.entries(values)) { const path = key.split('.'); let target = this.data; for (const part of path.slice(0, -1)) target = target[part]; target[path.at(-1)] = value; } } };
}
const tick = () => new Promise(resolve => setImmediate(resolve));
test.describe('coordination page behavior', () => {
  let storage, mode, reply, contact, calls, toasts;
  test.beforeEach(() => {
    mode = config.mode; config.mode = 'demo'; reply = store.agentReply; contact = store.getOrderContact;
    storage = new Map([['sessionToken', 'session-a'], ['demoRole', 'user']]); calls = []; toasts = [];
    global.getApp = () => ({ globalData: { role: storage.get('demoRole') } });
    global.wx = { getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, structuredClone(value)),
      showToast: options => toasts.push(options.title), showModal: options => options.success && options.success({ confirm: true }),
      makePhoneCall: options => { calls.push(options.phoneNumber); if (options.success) options.success({}); } };
  });
  test.afterEach(() => { config.mode = mode; store.agentReply = reply; store.getOrderContact = contact; });
  function form() {
    const page = mount('pages/form/index');
    page.setData({ departments: [{ id: '内科', label: '内科' }], 'order.hospitalId': 'h1', 'order.hospital': '示例医院', 'order.department': '内科' });
    return page;
  }
  test('AI advice uses only explicit symptom and directory context without choosing a department', async () => {
    const page = form(); assert.equal(typeof page.askDepartment, 'function');
    let messages;
    store.agentReply = async value => { messages = value; return { reply: '请参考医院分诊意见。' }; };
    page.symptoms({ detail: { value: '最近有些不舒服，想咨询就诊科室' } }); await page.askDepartment();
    assert.equal(page.data.departmentAdvice, '请参考医院分诊意见。');
    assert.equal(page.data.order.department, '内科');
    assert.match(messages[0].content, /示例医院/);
    assert.match(messages[0].content, /最近有些不舒服/);
    assert.equal(JSON.stringify(messages).includes('patientName'), false);
    assert.equal(page.data.adviceBusy, false);
  });
  test('failed AI advice keeps the symptom text available for retry', async () => {
    const page = form(); assert.equal(typeof page.askDepartment, 'function');
    store.agentReply = async () => { throw new Error('网络连接失败'); };
    page.symptoms({ detail: { value: '咨询科室' } }); await page.askDepartment();
    assert.equal(page.data.symptomText, '咨询科室'); assert.match(page.data.adviceError, /网络/); assert.equal(page.data.adviceBusy, false);
  });
  test('old hospital replies and replies after hiding cannot restore department advice', async () => {
    const page = form(); assert.equal(typeof page.askDepartment, 'function'); let finish;
    store.agentReply = () => new Promise(resolve => { finish = resolve; });
    page.symptoms({ detail: { value: '咨询科室' } }); const pending = page.askDepartment();
    await page.hospital({ detail: { item: { id: 'h2', name: '另一所医院', departments: ['骨科'] } } });
    finish({ reply: '旧医院回复' }); await pending; assert.equal(page.data.departmentAdvice, '');
    page.symptoms({ detail: { value: '新的问题' } }); const hidden = page.askDepartment(); page.onHide();
    finish({ reply: '隐藏后返回' }); await hidden; assert.equal(page.data.departmentAdvice, ''); assert.equal(page.data.adviceBusy, false);
  });
  test('session changes discard in-flight advice and symptom edits clear old advice', async () => {
    const page = form(); assert.equal(typeof page.askDepartment, 'function'); let finish;
    store.agentReply = () => new Promise(resolve => { finish = resolve; });
    page.symptoms({ detail: { value: '咨询科室' } }); const pending = page.askDepartment(); storage.set('demoRole', 'guide');
    finish({ reply: '旧账号回复' }); await pending; assert.equal(page.data.departmentAdvice, ''); assert.equal(page.data.adviceBusy, false);
    page.setData({ departmentAdvice: '之前的建议' }); page.symptoms({ detail: { value: '修改描述' } }); assert.equal(page.data.departmentAdvice, '');
  });
  test('hospital changes clear the selected meeting and the next step requires a meeting', async () => {
    const page = form(); const original = { type: 'custom', detail: '原医院二楼' };
    page.setData({ 'order.meeting': original }); await page.hospital({ detail: { item: { id: 'h2', name: '新医院', departments: ['内科'] } } });
    assert.equal(page.data.order.meeting.type, ''); assert.equal(page.data.order.meeting.detail, '');
    page.setData({ step: 2, 'order.department': '内科', 'order.visitAt': '2026-12-01 09:00' }); page.next();
    assert.equal(page.data.step, 2); assert.match(toasts.at(-1), /地点/);
  });
  test('native calls are made only for API contact results and never persist the number', async () => {
    assert.equal(typeof store.getOrderContact, 'function'); config.mode = 'api';
    const button = mount('components/order-contact/index', 'Component'); button.properties = { orderId: 'o1', enabled: true }; button.data.enabled = true;
    store.getOrderContact = async () => ({ role: 'guide', name: '陪诊师', maskedPhone: '138****0000', phoneNumber: '13800000000' });
    await button.call(); assert.deepEqual(calls, ['13800000000']); assert.equal(JSON.stringify([...storage.values()]).includes('13800000000'), false);
    config.mode = 'demo'; store.getOrderContact = async () => ({ role: 'guide', demo: true, name: '示例陪诊师' });
    await button.call(); assert.equal(calls.length, 1); assert.equal(button.data.busy, false);
  });
  test('late contact results after leaving or switching account cannot start a call', async () => {
    assert.equal(typeof store.getOrderContact, 'function'); config.mode = 'api'; let finish;
    store.getOrderContact = () => new Promise(resolve => { finish = resolve; });
    const button = mount('components/order-contact/index', 'Component'); button.properties = { orderId: 'o1', enabled: true }; button.data.enabled = true;
    const pending = button.call(); button.pageLifetimes.hide.call(button);
    finish({ phoneNumber: '13800000000' }); await pending; assert.equal(calls.length, 0);
    const second = button.call(); storage.set('sessionToken', 'session-b'); finish({ phoneNumber: '13800000000' }); await second;
    assert.equal(calls.length, 0); assert.equal(button.data.busy, false);
  });
  test('a public order without server capabilities exposes no new private actions', async () => {
    const original = store.getOrder;
    store.getOrder = async () => ({ id: 'public', status: 'pending', hospital: '示例医院', events: [], serviceItems: [] });
    try {
      storage.set('demoRole', 'guide'); const page = mount('pages/detail/index'); page.onLoad({ id: 'public' }); page.onShow(); await tick();
      assert.equal(page.data.order.canCall, false); assert.equal(page.data.order.canEditMeeting, false); assert.equal(page.data.order.canConfirmMeeting, false);
    } finally { store.getOrder = original; }
  });
  test('a chosen meeting reaches the created order through the booking submit action', async () => {
    const page = form();
    page.meeting({ detail: { value: { type: 'custom', detail: '门诊楼服务台旁' } } });
    page.setData({
      'order.patientId': 'patient_self',
      'order.packageId': 'pkg_normal',
      'order.packageName': '普通门诊陪诊',
      'order.amountCents': 19900,
      'order.serviceItems': ['陪同挂号'],
      date: '2026-12-01',
      time: '09:00',
      'order.visitAt': '2026-12-01 09:00',
      'order.patientName': '本人',
    });
    let redirected = ''; global.wx.redirectTo = options => { redirected = options.url; };
    await page.submit();
    const created = (await store.listOrders())[0];
    assert.equal(created.meeting.detail, '门诊楼服务台旁'); assert.equal(created.meeting.revision, 1);
    assert.match(redirected, /\/pages\/detail\/index\?id=/); assert.equal(page.data.busy, false);
  });
  test('detail saves the selected location and the other participant confirms that version', async () => {
    const created = await store.createOrder({ patientId: 'patient_self', packageId: 'pkg_normal', hospitalId: 'hospital_pumch_bj', hospital: '示例医院', department: '内科', visitAt: '2026-12-01 09:00', serviceItems: ['陪同挂号'], meeting: { type: 'main_entrance', detail: '' } });
    storage.set('demoRole', 'guide'); await store.acceptOrder(created.id);
    storage.set('demoRole', 'user'); await store.payOrder(created.id);
    const page = mount('pages/detail/index'); page.onLoad({ id: created.id }); page.onShow(); await tick();
    page.editMeeting(); page.meeting({ detail: { value: { type: 'custom', detail: '门诊楼服务台旁' } } }); await page.saveMeeting(); await tick();
    assert.equal(page.data.meetingEditing, false); assert.equal(page.data.order.meeting.revision, 2); assert.match(page.data.order.meetingText, /服务台/);
    storage.set('demoRole', 'guide'); page.onShow(); await tick(); assert.equal(page.data.order.canConfirmMeeting, true);
    await page.confirmMeeting(); await tick();
    assert.equal(page.data.order.meetingAgreed, true); assert.equal(page.data.order.canConfirmMeeting, false);
    page.editMeeting(); await page.saveMeeting(); await tick();
    assert.equal(page.data.order.meeting.revision, 2); assert.equal(page.data.order.meetingAgreed, true);
  });
  test('contact errors or malformed numbers never open the dialer', async () => {
    config.mode = 'api';
    const button = mount('components/order-contact/index', 'Component'); button.properties = { orderId: 'o1', enabled: true };
    store.getOrderContact = async () => { throw new Error('订单已结束'); }; await button.call();
    assert.equal(calls.length, 0); assert.match(toasts.at(-1), /订单已结束/);
    store.getOrderContact = async () => ({ phoneNumber: '138****0000' }); await button.call();
    assert.equal(calls.length, 0); assert.match(toasts.at(-1), /可用联系电话/); assert.equal(button.data.busy, false);
    button.properties.enabled = false; await button.call(); assert.equal(calls.length, 0);
  });
});
