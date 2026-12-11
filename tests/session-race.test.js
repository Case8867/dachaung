const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const config = require('../miniprogram/config');

// 用 vm 加载 messages 页，注入可控 store/wx，直接驱动页面方法验证会话竞态。
function mountMessages(store) {
  const source = fs.readFileSync(path.join(__dirname, '../miniprogram/pages/messages/index.js'), 'utf8');
  let definition;
  vm.runInNewContext(source, {
    Page: (v) => { definition = v; },
    wx: global.wx,
    getApp: () => ({ globalData: { role: 'user' } }),
    require: (name) => {
      if (name.endsWith('/store')) return store;
      if (name.endsWith('/ui')) return require('../miniprogram/utils/ui');
      return require(path.resolve(path.join(__dirname, '../miniprogram/pages/messages'), name));
    },
    Date, Math, setTimeout, clearTimeout,
  });
  const page = { ...definition, ...definition.methods, data: structuredClone(definition.data),
    setData(values) { Object.assign(this.data, values); } };
  return page;
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

test.describe('服务端会话请求竞态保护', () => {
  let prevMode, storage;
  test.beforeEach(() => {
    prevMode = config.mode; config.mode = 'api';
    storage = new Map([['sessionToken', 'token-account-1']]);
    global.getApp = () => ({ globalData: { role: 'user' } });
    global.wx = {
      getStorageSync: (k) => storage.get(k),
      setStorageSync: (k, v) => storage.set(k, structuredClone(v)),
      removeStorageSync: (k) => storage.delete(k),
      getWindowInfo: () => ({ windowWidth: 390 }),
      showToast() {}, showModal() { },
    };
  });
  test.afterEach(() => { config.mode = prevMode; });

  test('恢复会话A尚未返回时新建会话B，A迟到结果不得覆盖B', async () => {
    const aDeferred = deferred();
    const store = {
      aiGetConversation: () => aDeferred.promise,
      aiMessages: () => aDeferred.promise,
      aiCreateConversation: async () => ({ id: 'conv-B' }),
      aiConversations: async () => [],
      aiStreamMessage: () => null,
    };
    const page = mountMessages(store);
    page.session = 'token-account-1'; page.role = 'user'; page.unloaded = false;
    page.setData({ serverMode: true, busy: false });
    page.conversationId = 'conv-A-old';

    // 1) 发起恢复 A（挂起）
    const restorePromise = page.restoreServerConversation(
      { currentTarget: { dataset: { id: 'conv-A' } } }, true
    );
    // 2) 期间新建会话 B
    await page.newConversation();
    assert.equal(page.conversationId, 'conv-B', '新建后应停留在 B');

    // 3) A 的详情/消息请求此刻才返回
    aDeferred.resolve({ contextEnabled: true }, [{ id: 'm1', role: 'user', content: 'A的旧消息' }]);
    await restorePromise;

    // 4) 断言：界面仍在 B，未被 A 覆盖
    assert.equal(page.conversationId, 'conv-B', '迟到的 A 结果不得把会话切回 A');
    assert.equal(page.data.messages.length, 0, 'A 的历史消息不得写入 B');
    assert.equal(page.data.contextEnabled, false, 'A 的上下文开关状态不得写入 B');
  });

  test('账号切换后迟到的旧账号会话列表不得覆盖新账号列表', async () => {
    const oldListDeferred = deferred();
    let call = 0;
    const store = {
      aiConversations: () => { call += 1; return call === 1 ? oldListDeferred.promise : Promise.resolve([{ id: 'new-account-conv' }]); },
      aiGetConversation: async () => ({ contextEnabled: false }),
      aiMessages: async () => [],
      aiCreateConversation: async () => ({ id: 'x' }),
    };
    const page = mountMessages(store);
    page.session = 'token-account-1'; page.role = 'user'; page.unloaded = false;
    page.setData({ serverMode: true, busy: false });

    // 账号1 发起列表加载（挂起）
    const firstReload = page.reloadConversations();
    // 账号切换：onShow 检测到 token 变化，递增代次并重新加载
    storage.set('sessionToken', 'token-account-2');
    await page.onShow();
    assert.deepEqual(page.data.history, [{ id: 'new-account-conv' }]);

    // 旧账号列表此刻返回
    oldListDeferred.resolve([{ id: 'old-account-conv' }]);
    await firstReload;
    assert.deepEqual(page.data.history, [{ id: 'new-account-conv' }], '旧账号列表不得覆盖新账号');
  });
});
