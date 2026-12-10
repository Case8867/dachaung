const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');
const ui = require('../miniprogram/utils/ui');

function mount(file, kind = 'Page') {
  let definition;
  const source = fs.readFileSync(path.join(__dirname, '../miniprogram', file), 'utf8');
  vm.runInNewContext(source, {
    [kind]: value => { definition = value; }, wx: global.wx, getApp: global.getApp,
    require: name => name.endsWith('/store') ? store : name.endsWith('/ui') ? ui : require(path.resolve(path.dirname(path.join(__dirname, '../miniprogram', file)), name)),
    Date, Math, setTimeout, clearTimeout,
  });
  return { ...definition, ...definition.methods, data: structuredClone(definition.data),
    setData(values) { Object.assign(this.data, values); } };
}

test.describe('redesigned navigation and assistant', () => {
  let previousMode, originalReply, storage, currentRole;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'demo'; originalReply = store.agentReply;
    storage = new Map(); currentRole = 'user';
    global.getApp = () => ({ globalData: { role: currentRole } });
    global.wx = {
      getStorageSync: key => storage.get(key),
      setStorageSync: (key, value) => storage.set(key, structuredClone(value)),
      removeStorageSync: key => storage.delete(key),
      getWindowInfo: () => ({ windowWidth: 390, windowHeight: 740, safeArea: { bottom: 716 } }),
      showToast() {},
    };
  });
  test.afterEach(() => { config.mode = previousMode; store.agentReply = originalReply; });

  test('assistant opens as a normal page while main navigation still switches tabs', () => {
    const routes = [];
    global.wx.switchTab = options => routes.push(['tab', options.url]);
    global.wx.navigateTo = options => routes.push(['page', options.url]);
    ui.open('/pages/messages/index?question=hello');
    ui.open('/pages/orders/index');
    assert.deepEqual(routes, [['page', '/pages/messages/index?question=hello'], ['tab', '/pages/orders/index']]);
  });

  test('drag release snaps to an edge, stays above bottom controls and remembers its position', () => {
    const entry = mount('components/assistant-entry/index.js', 'Component');
    entry.properties = { bottomInset: 80 };
    entry.restore();
    entry.start({ touches: [{ clientX: 340, clientY: 430 }] });
    entry.move({ touches: [{ clientX: 120, clientY: 900 }] });
    entry.end();
    assert.equal(entry.data.x, 8);
    assert.equal(entry.data.y, 552);
    const second = mount('components/assistant-entry/index.js', 'Component');
    second.properties = { bottomInset: 80 };
    second.restore();
    assert.equal(second.data.x, 8);
    assert.equal(second.data.y, entry.data.y);
    second.start({ touches: [{ clientX: 30, clientY: 400 }] });
    second.move({ touches: [{ clientX: 350, clientY: 300 }] });
    second.end();
    assert.equal(second.data.x, 310);
  });

  test('a drag does not accidentally navigate, but a tap opens the assistant', () => {
    const opened = [];
    global.wx.navigateTo = options => { opened.push(options.url); };
    const entry = mount('components/assistant-entry/index.js', 'Component');
    entry.properties = { bottomInset: 0 }; entry.restore();
    entry.start({ touches: [{ clientX: 340, clientY: 430 }] });
    entry.move({ touches: [{ clientX: 300, clientY: 440 }] });
    entry.end({ type: 'touchend' }); entry.handleTap();
    assert.equal(opened.length, 0);
    entry.start({ touches: [{ clientX: 340, clientY: 430 }] }); entry.end({ type: 'touchend' }); entry.handleTap();
    assert.deepEqual(opened, ['/pages/messages/index']);
  });

  test('a tap without a preceding touch sequence still opens the assistant', () => {
    let opened = '';
    global.wx.navigateTo = options => { opened = options.url; };
    const entry = mount('components/assistant-entry/index.js', 'Component');
    entry.handleTap();
    assert.equal(opened, '/pages/messages/index');
  });

  test('edge placement moves clear of a nearby action without returning to the center', () => {
    global.wx.createSelectorQuery = () => ({
      selectAll() { return this; },
      boundingClientRect(callback) { this.callback = callback; return this; },
      exec() { this.callback([{ left: 300, right: 382, top: 290, bottom: 370 }]); },
    });
    const entry = mount('components/assistant-entry/index.js', 'Component');
    entry.properties = { bottomInset: 80 }; entry.restore();
    entry.setData({ y: 300 }); entry.avoidControls();
    assert.equal(entry.data.x, 310);
    assert.ok(entry.data.y + 84 <= 286 || entry.data.y >= 374);
    assert.equal(storage.get('assistantPosition').side, 'right');
  });

  test('new conversation preserves old history and drafts survive leaving the page', async () => {
    const page = mount('pages/messages/index.js');
    page.onLoad({}); page.onShow();
    store.agentReply = async () => ({ reply: '带好医保卡与就诊资料。' });
    page.input({ detail: { value: '需要什么资料？' } }); await page.send();
    page.newConversation();
    assert.equal(page.data.messages.length, 0);
    assert.equal(page.data.history.length, 1);
    page.restoreConversation({ currentTarget: { dataset: { id: page.data.history[0].id } } });
    assert.equal(page.data.messages[1].content, '带好医保卡与就诊资料。');
    page.input({ detail: { value: '还想问一下时间' } }); page.onHide();
    const next = mount('pages/messages/index.js'); next.onLoad({}); next.onShow();
    assert.equal(next.data.draft, '还想问一下时间');
    assert.equal(next.data.messages.length, 2);
  });

  test('failed assistant request keeps the question available for retry', async () => {
    const page = mount('pages/messages/index.js'); page.onLoad({}); page.onShow();
    store.agentReply = async () => { throw new Error('网络连接失败'); };
    page.input({ detail: { value: '如何预约？' } }); await page.send();
    assert.equal(page.data.draft, '如何预约？');
    assert.equal(page.data.messages.length, 0);
    assert.equal(page.data.busy, false);
    assert.match(page.data.error, /网络连接失败/);
  });

  test('a failure after leaving the assistant restores the question on the next visit', async () => {
    const page = mount('pages/messages/index.js'); page.onLoad({}); page.onShow();
    let rejectReply;
    store.agentReply = () => new Promise((resolve, reject) => { rejectReply = reject; });
    page.input({ detail: { value: '怎么选择医院？' } });
    const pending = page.send(); page.onUnload();
    rejectReply(new Error('网络中断')); await pending;
    const next = mount('pages/messages/index.js'); next.onLoad({}); next.onShow();
    assert.equal(next.data.draft, '怎么选择医院？');
    assert.equal(next.data.busy, false);
  });

  test('order filters show an empty result for an absent status and retain the full list', async () => {
    const original = store.listOrders;
    store.listOrders = async () => [
      { id: 'one', visitAt: '2026-12-01 08:30', status: 'accepted' },
      { id: 'two', visitAt: '2026-12-02 09:15', status: 'completed' },
    ];
    try {
      const page = mount('pages/orders/index.js'); page.refresh();
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(page.data.listing.visible[0].timeText, '08:30');
      page.filter({ currentTarget: { dataset: { value: 'WAIT_PROVIDER' } } });
      assert.equal(page.data.listing.visible.length, 0);
      page.filter({ currentTarget: { dataset: { value: 'COMPLETED' } } });
      assert.equal(page.data.listing.visible[0].id, 'two');
      page.filter({ currentTarget: { dataset: { value: 'all' } } });
      assert.equal(page.data.listing.visible.length, 2);
    } finally { store.listOrders = original; }
  });

  test('an old account order response cannot update either orders or the filtered display', async () => {
    const original = store.listOrders; let resolveOrders;
    store.listOrders = () => new Promise(resolve => { resolveOrders = resolve; });
    try {
      const page = mount('pages/orders/index.js'); page.refresh(); currentRole = 'guide';
      resolveOrders([{ id: 'private', visitAt: '2026-12-01 08:30', status: 'accepted' }]);
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(page.data.listing.orders.length, 0);
      assert.equal(page.data.listing.visible.length, 0);
    } finally { store.listOrders = original; }
  });

  test('a reply from a prior account cannot populate a newly opened session', async () => {
    const page = mount('pages/messages/index.js'); page.onLoad({}); page.onShow();
    let finish;
    store.agentReply = () => new Promise(resolve => { finish = resolve; });
    page.input({ detail: { value: '旧账号的问题' } }); const pending = page.send();
    currentRole = 'guide'; page.onShow();
    finish({ reply: '旧账号的回复' }); await pending;
    assert.equal(page.data.messages.length, 0);
    assert.equal(page.data.busy, false);
    assert.equal(storage.get('agentHistory-guide'), undefined);
  });
});
