const store = require('../../utils/store');
const ui = require('../../utils/ui');
const config = require('../../config');

function session() { return ui.demo ? ui.role() : wx.getStorageSync('sessionToken'); }
function localConversationId() { return 'chat-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7); }
function clientId(tag) { return (tag || 'cli') + '-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8); }
function demoKey() { return 'agentHistory-' + ui.role(); }
function activeKey() { return 'ai-active-conversation-' + String(session() || '').slice(-12); }

Page({
  data: {
    messages: [], history: [], draft: '', busy: false, error: '', showHistory: false,
    keyboardHeight: 0, statusBarHeight: 24, navHeight: 44, navRight: 104, scrollTarget: '',
    quick: ['就诊前要准备哪些资料？', '第一次预约陪诊，怎么开始？', '陪诊能帮我做什么？'],
    // E：服务端会话状态
    serverMode: false, contextEnabled: false,
  },

  onLoad(options) {
    const info = wx.getWindowInfo();
    const statusBarHeight = info.statusBarHeight || 0;
    const capsule = typeof wx.getMenuButtonBoundingClientRect === 'function' && wx.getMenuButtonBoundingClientRect();
    this.initialQuestion = options.question || '';
    this.setData({
      statusBarHeight,
      navHeight: capsule ? capsule.height + (capsule.top - statusBarHeight) * 2 : 44,
      navRight: capsule ? info.windowWidth - capsule.left + 6 : 104,
      serverMode: config.mode === 'api',
    });
  },

  async onShow() {
    const current = session(), changed = this.session !== current;
    if (changed) {
      // 账号切换：作废旧会话恢复、会话列表、发送请求三类异步结果，防止旧账号数据覆盖新账号
      this.requestGeneration = (this.requestGeneration || 0) + 1;
      this.conversationRequestGen = (this.conversationRequestGen || 0) + 1;
      this.listRequestGen = (this.listRequestGen || 0) + 1;
    }
    this.session = current; this.role = ui.role(); this.unloaded = false;
    if (this.data.serverMode) {
      await this.reloadConversations();
      if (changed || !this.data.busy) await this.openActiveConversation();
    } else {
      this.historyKey = demoKey();
      if (changed || !this.data.busy) {
        const messages = wx.getStorageSync(this.historyKey) || [];
        const history = wx.getStorageSync(this.historyKey + '-conversations') || [];
        this.conversationId = wx.getStorageSync(this.historyKey + '-active') || localConversationId();
        this.setData({ messages, history, draft: wx.getStorageSync(this.historyKey + '-draft') || '', error: '', ...(changed ? { busy: false, showHistory: false } : {}) });
      }
    }
    if (this.initialQuestion) { this.setData({ draft: this.initialQuestion }); this.initialQuestion = ''; this.send(); }
  },

  onHide() { this.saveDraft(); this.abortStream(); },
  onUnload() { this.saveDraft(); this.unloaded = true; this.abortStream(); },
  abortStream() { if (this.streamTask) { try { this.streamTask.abort(); } catch (e) {} this.streamTask = null; } },

  saveDraft() {
    if (!this.data.serverMode && this.historyKey && this.session === session()) {
      wx.setStorageSync(this.historyKey + '-draft', this.data.draft);
    } else if (this.data.serverMode) {
      wx.setStorageSync('ai-draft-' + String(this.session || '').slice(-12), this.data.draft);
    }
  },
  input(e) { this.setData({ draft: e.detail.value }); this.saveDraft(); },
  keyboard(e) { this.setData({ keyboardHeight: e.detail.height || 0, scrollTarget: 'chat-bottom' }); },
  quick(e) { if (this.data.busy) return; this.setData({ draft: e.currentTarget.dataset.text }); this.send(); },
  noop() {},
  back() { wx.navigateBack({ fail: () => ui.open('/pages/home/index') }); },
  reference() { wx.showModal({ title: '就医流程参考', content: '小伴提供就医流程参考。诊断、用药和急症请咨询医生；请勿发送身份证号等敏感信息。', showCancel: false }); },

  // ---------- 演示模式会话（保留旧逻辑，form 页等仍用 agentReply）----------
  saveDemoConversation(messages) {
    wx.setStorageSync(this.historyKey, messages);
    wx.setStorageSync(this.historyKey + '-active', this.conversationId);
    if (!messages.length) return;
    const first = messages.find(message => message.role === 'user');
    const entry = { id: this.conversationId, title: (first ? first.content : '就医咨询').slice(0, 36), updatedAt: new Date().toISOString().slice(0, 10), messages };
    const history = [entry, ...this.data.history.filter(item => item.id !== entry.id)].slice(0, 12);
    wx.setStorageSync(this.historyKey + '-conversations', history);
    if (!this.unloaded) this.setData({ history });
  },

  // ---------- 服务端会话（E-1/E-2/E-3）----------
  async reloadConversations() {
    const listGen = (this.listRequestGen = (this.listRequestGen || 0) + 1);
    try {
      const list = await store.aiConversations('ACTIVE', 50);
      // 代次/账号/生命周期三重校验：过期列表不得覆盖当前账号的会话列表
      if (this.listRequestGen === listGen && !this.unloaded && this.session === session()) {
        this.setData({ history: Array.isArray(list) ? list : [] });
      }
    } catch (error) {
      if (this.listRequestGen === listGen && !this.unloaded && this.session === session()) {
        this.setData({ error: error.message || '会话列表加载失败' });
      }
    }
  },

  async openActiveConversation() {
    const active = wx.getStorageSync(activeKey());
    const id = active || (this.data.history.length ? this.data.history[0].id : '');
    if (id) return this.restoreServerConversation({ currentTarget: { dataset: { id } } }, true);
    await this.newConversation();
  },

  async restoreServerConversation(e, silent) {
    const id = e && e.currentTarget && e.currentTarget.dataset.id;
    if (!id || this.data.busy) return;
    const requestGen = (this.conversationRequestGen = (this.conversationRequestGen || 0) + 1);
    const account = this.session;
    try {
      const [conv, page] = await Promise.all([
        store.aiGetConversation(id),
        store.aiMessages(id, '', 50),
      ]);
      // 三重校验：代次（期间切换/新建会话）、账号身份（期间换账号）、页面生命周期
      if (this.conversationRequestGen !== requestGen || this.unloaded || this.session !== account || session() !== account) return;
      const rows = Array.isArray(page) ? page : (page.items || page.messages || []);
      const messages = rows.map(m => ({ id: m.id, role: m.role, content: m.content, status: m.status, errorClass: m.errorClass, usedContext: m.usedContext }));
      this.conversationId = id;
      wx.setStorageSync(activeKey(), id);
      this.setData({
        messages, contextEnabled: !!conv.contextEnabled,
        showHistory: false, error: '', scrollTarget: 'chat-bottom',
      });
      if (!silent) wx.showToast({ title: '已切换会话', icon: 'none' });
    } catch (error) {
      // 异常路径与成功路径保持一致的身份校验：token 已变（即使 onShow 未执行）也不写旧账号提示
      if (this.conversationRequestGen === requestGen && !silent && !this.unloaded && this.session === account && session() === account) {
        this.setData({ error: error.message || '会话加载失败' });
      }
    }
  },

  async newConversation() {
    if (this.data.busy) return ui.notify(new Error('请等待本次回复完成'));
    // 新建会话即作废正在进行的会话恢复请求：否则 A 的异步结果会在 B 建立后覆盖界面
    this.conversationRequestGen = (this.conversationRequestGen || 0) + 1;
    if (!this.data.serverMode) {
      this.saveDemoConversation(this.data.messages);
      this.conversationId = localConversationId();
      wx.setStorageSync(this.historyKey, []);
      wx.setStorageSync(this.historyKey + '-active', this.conversationId);
      this.setData({ messages: [], draft: '', error: '', showHistory: false, scrollTarget: '' });
      this.saveDraft();
      return;
    }
    this.abortStream();
    const createGen = this.conversationRequestGen;
    const account = this.session;
    try {
      const conv = await store.aiCreateConversation('', '');
      // 创建请求返回后同样校验：期间换账号/再次新建/页面卸载，均不得写入旧结果
      if (this.conversationRequestGen !== createGen || this.unloaded || this.session !== account || session() !== account) return;
      this.conversationId = conv.id;
      wx.setStorageSync(activeKey(), conv.id);
      await this.reloadConversations();
      if (!this.unloaded && this.conversationRequestGen === createGen) {
        this.setData({ messages: [], draft: '', error: '', showHistory: false, scrollTarget: '', contextEnabled: false });
        this.saveDraft();
      }
    } catch (error) {
      if (this.conversationRequestGen === createGen && !this.unloaded && this.session === account && session() === account) {
        this.setData({ error: error.message || '新建会话失败' });
      }
    }
  },

  openHistory() { if (!this.data.busy) this.setData({ showHistory: true }); },
  closeHistory() { this.setData({ showHistory: false }); },
  restoreConversation(e) {
    if (this.data.serverMode) return this.restoreServerConversation(e);
    if (this.data.busy) return;
    const entry = this.data.history.find(item => item.id === e.currentTarget.dataset.id);
    if (!entry) return;
    this.saveDemoConversation(this.data.messages);
    this.conversationId = entry.id;
    this.setData({ messages: entry.messages, draft: '', error: '', showHistory: false, scrollTarget: 'chat-bottom' });
    wx.setStorageSync(this.historyKey, entry.messages);
    wx.setStorageSync(this.historyKey + '-active', entry.id);
    this.saveDraft();
  },

  async archiveConversation(e) {
    if (!this.data.serverMode || this.data.busy) return;
    const id = e && e.currentTarget && e.currentTarget.dataset.id;
    if (!id) return;
    try {
      await store.aiArchiveConversation(id);
      wx.showToast({ title: '已归档', icon: 'none' });
      await this.reloadConversations();
      if (id === this.conversationId) {
        // 归档的是当前会话：清空并新建，避免继续在已归档会话上操作
        wx.removeStorageSync(activeKey());
        await this.newConversation();
      }
    } catch (error) { ui.notify(error); }
  },

  async deleteConversation(e) {
    if (!this.data.serverMode || this.data.busy) return;
    const id = e && e.currentTarget && e.currentTarget.dataset.id;
    if (!id) return;
    const choice = await new Promise(resolve => wx.showModal({ title: '删除会话', content: '删除后不可恢复，确定继续？', success: r => resolve(r.confirm) }));
    if (!choice) return;
    try {
      await store.aiDeleteConversation(id);
      if (id === this.conversationId) wx.removeStorageSync(activeKey());
      wx.showToast({ title: '已删除', icon: 'none' });
      await this.reloadConversations();
      if (id === this.conversationId) await this.newConversation();
    } catch (error) { ui.notify(error); }
  },

  // E-3：健康上下文开关（默认关闭，绝不偷偷开启）
  async toggleContext() {
    if (this.data.busy) return ui.notify(new Error('请等待本次回复完成'));
    if (!this.conversationId) return ui.notify(new Error('会话未就绪'));
    const next = !this.data.contextEnabled;
    try {
      await store.aiSetContext(this.conversationId, next);
      this.setData({ contextEnabled: next });
      wx.showToast({ title: next ? '已开启健康上下文（仅本次会话）' : '已关闭健康上下文', icon: 'none' });
    } catch (error) {
      const message = error && error.statusCode === 403
        ? '未获得 AI 健康资料授权，请联系家人授权后再开启'
        : (error.message || '设置失败');
      this.setData({ error: message });
    }
  },

  async send() {
    const content = this.data.draft.trim();
    if (this.data.busy || !content) return;
    if (content.length > 1000) return ui.notify(new Error('消息不能超过 1000 字'));
    const role = this.role, account = this.session, generation = (this.requestGeneration || 0) + 1;
    this.requestGeneration = generation;
    const current = () => this.requestGeneration === generation && this.session === account && ui.role() === role && session() === account;

    const userMsg = { id: clientId('u'), role: 'user', content };
    const assistantId = clientId('a');
    if (!this.data.serverMode) {
      // demo 分支保留旧语义：只追加用户消息，成功后由 sendDemo 追加回复
      const messages = [...this.data.messages, userMsg];
      this.setData({ busy: true, error: '', draft: '', messages, scrollTarget: 'chat-bottom' });
      this.saveDraft();
      return this.sendDemo(content, messages, current);
    }
    const messages = [...this.data.messages, userMsg, { id: assistantId, role: 'assistant', content: '', streaming: true }];
    this.setData({ busy: true, error: '', draft: '', messages, scrollTarget: 'chat-bottom' });
    this.saveDraft();
    return this.sendServer(content, messages, userMsg.id, assistantId, current);
  },

  async sendDemo(content, messages, current) {
    try {
      const context = []; let bytes = 0;
      for (const message of messages.slice(0, -1).slice(-20).reverse()) {
        const cost = unescape(encodeURIComponent(message.content)).length;
        if (bytes + cost > 50000) break;
        context.unshift({ role: message.role, content: message.content }); bytes += cost;
      }
      const result = await store.agentReply(context);
      if (!result || typeof result.reply !== 'string' || !result.reply.trim()) throw new Error('智能体未返回有效回复，请重试');
      if (!current()) return;
      const next = messages.concat([{ id: clientId('a'), role: 'assistant', content: result.reply }]);
      const recent = next.slice(-60);
      this.saveDemoConversation(recent);
      if (!this.unloaded) this.setData({ messages: recent, scrollTarget: 'chat-bottom' });
    } catch (error) {
      if (current()) {
        wx.setStorageSync(this.historyKey + '-draft', content);
        if (!this.unloaded) this.setData({ messages: messages.slice(0, -1), draft: content, error: error.message + '，问题已保留，可再次发送。' });
      }
    } finally { if (current() && !this.unloaded) this.setData({ busy: false }); }
  },

  sendServer(content, messages, userMsgId, assistantId, current) {
    const cid = this.conversationId;
    if (!cid) {
      this.setData({ messages: messages.slice(0, -2), error: '会话未就绪，请新建会话后重试', busy: false });
      return;
    }
    const clientMessageId = clientId('cli');
    const useContext = !!this.data.contextEnabled; // 只有显式开启后才请求健康上下文
    let acc = '';
    let finished = false;
    const finish = (updates, extra) => {
      if (finished || !current()) return;
      finished = true;
      this.streamTask = null;
      if (!this.unloaded) this.setData({ messages: updates, scrollTarget: 'chat-bottom', busy: false, ...(extra || {}) });
    };
    // 失败时移除本次追加的 user 与空 assistant，仅回填草稿，避免重发时消息重复
    const revertOnError = (message) => {
      finish(messages.filter(m => m.id !== userMsgId && m.id !== assistantId), {
        draft: content,
        error: message + '，问题已保留，可再次发送。',
      });
      wx.setStorageSync('ai-draft-' + String(this.session || '').slice(-12), content);
    };
    try {
      this.streamTask = store.aiStreamMessage(cid, { content, clientMessageId, useContext }, {
        onEvent: ({ type, payload }) => {
          if (!current() || finished || type !== 'delta' || typeof payload.content !== 'string') return;
          acc += payload.content;
          const updated = messages.map(m => m.id === assistantId ? { ...m, content: acc } : m);
          if (!this.unloaded) this.setData({ messages: updated, scrollTarget: 'chat-bottom' });
        },
        onDone: (payload) => {
          const finalMsg = (payload && payload.assistantMessage) || {};
          const finalContent = finalMsg.content || acc;
          const updated = messages.map(m => m.id === assistantId ? { ...m, content: finalContent, streaming: false, status: finalMsg.status || 'COMPLETED' } : m);
          finish(updated);
        },
        onError: (message) => revertOnError(message),
      });
      if (!this.streamTask) { revertOnError('当前微信版本不支持流式回复，请升级微信后重试'); }
    } catch (error) {
      revertOnError(error.message || '发送失败，请重试');
    }
  },
});
