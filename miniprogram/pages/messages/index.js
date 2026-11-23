const store = require('../../utils/store');
const ui = require('../../utils/ui');
function session() { return ui.demo ? ui.role() : wx.getStorageSync('sessionToken'); }
function conversationId() { return 'chat-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7); }
Page({
  data: { messages: [], history: [], draft: '', busy: false, error: '', showHistory: false, keyboardHeight: 0, statusBarHeight: 24, navHeight: 44, navRight: 104, scrollTarget: '', quick: ['就诊前要准备哪些资料？', '第一次预约陪诊，怎么开始？', '陪诊能帮我做什么？'] },
  onLoad(options) {
    const info = wx.getWindowInfo();
    const statusBarHeight = info.statusBarHeight || 0;
    const capsule = typeof wx.getMenuButtonBoundingClientRect === 'function' && wx.getMenuButtonBoundingClientRect();
    this.initialQuestion = options.question || '';
    this.setData({ statusBarHeight, navHeight: capsule ? capsule.height + (capsule.top - statusBarHeight) * 2 : 44, navRight: capsule ? info.windowWidth - capsule.left + 6 : 104 });
  },
  onShow() {
    const current = session(), changed = this.session !== current;
    if (changed) this.requestGeneration = (this.requestGeneration || 0) + 1;
    this.session = current; this.role = ui.role(); this.unloaded = false;
    this.historyKey = ui.demo ? 'agentHistory-' + this.role : 'agentHistory-session-' + String(current || '').slice(-12);
    if (changed || !this.data.busy) {
      const messages = wx.getStorageSync(this.historyKey) || [];
      const history = wx.getStorageSync(this.historyKey + '-conversations') || [];
      this.conversationId = wx.getStorageSync(this.historyKey + '-active') || conversationId();
      this.setData({ messages, history, draft: wx.getStorageSync(this.historyKey + '-draft') || '', error: '', ...(changed ? { busy: false, showHistory: false } : {}) });
    }
    if (this.initialQuestion) { this.setData({ draft: this.initialQuestion }); this.initialQuestion = ''; this.send(); }
  },
  onHide() { this.saveDraft(); },
  onUnload() { this.saveDraft(); this.unloaded = true; },
  saveDraft() { if (this.historyKey && this.session === session()) wx.setStorageSync(this.historyKey + '-draft', this.data.draft); },
  input(e) { this.setData({ draft: e.detail.value }); this.saveDraft(); },
  keyboard(e) { this.setData({ keyboardHeight: e.detail.height || 0, scrollTarget: 'chat-bottom' }); },
  quick(e) { if (this.data.busy) return; this.setData({ draft: e.currentTarget.dataset.text }); this.send(); },
  saveConversation(messages) {
    wx.setStorageSync(this.historyKey, messages);
    wx.setStorageSync(this.historyKey + '-active', this.conversationId);
    if (!messages.length) return;
    const first = messages.find(message => message.role === 'user');
    const entry = { id: this.conversationId, title: (first ? first.content : '就医咨询').slice(0, 36), updatedAt: new Date().toISOString().slice(0, 10), messages };
    const history = [entry, ...this.data.history.filter(item => item.id !== entry.id)].slice(0, 12);
    wx.setStorageSync(this.historyKey + '-conversations', history);
    if (!this.unloaded) this.setData({ history });
  },
  newConversation() {
    if (this.data.busy) return ui.notify(new Error('请等待本次回复完成'));
    this.saveConversation(this.data.messages);
    this.conversationId = conversationId();
    wx.setStorageSync(this.historyKey, []);
    wx.setStorageSync(this.historyKey + '-active', this.conversationId);
    this.setData({ messages: [], draft: '', error: '', showHistory: false, scrollTarget: '' });
    this.saveDraft();
  },
  openHistory() { if (!this.data.busy) this.setData({ showHistory: true }); },
  closeHistory() { this.setData({ showHistory: false }); },
  noop() {},
  restoreConversation(e) {
    if (this.data.busy) return;
    const entry = this.data.history.find(item => item.id === e.currentTarget.dataset.id);
    if (!entry) return;
    this.saveConversation(this.data.messages);
    this.conversationId = entry.id;
    this.setData({ messages: entry.messages, draft: '', error: '', showHistory: false, scrollTarget: 'chat-bottom' });
    wx.setStorageSync(this.historyKey, entry.messages);
    wx.setStorageSync(this.historyKey + '-active', entry.id);
    this.saveDraft();
  },
  back() { wx.navigateBack({ fail: () => ui.open('/pages/home/index') }); },
  reference() { wx.showModal({ title: '就医流程参考', content: '小伴提供就医流程参考。诊断、用药和急症请咨询医生；请勿发送身份证号等敏感信息。', showCancel: false }); },
  async send() {
    const content = this.data.draft.trim(); if (this.data.busy || !content) return;
    if (content.length > 1000) return ui.notify(new Error('消息不能超过 1000 字'));
    const role = this.role, account = this.session, generation = (this.requestGeneration || 0) + 1;
    this.requestGeneration = generation;
    const current = () => this.requestGeneration === generation && this.session === account && ui.role() === role && session() === account;
    const messages = [...this.data.messages, { id: 'u-' + Date.now(), role: 'user', content }];
    this.setData({ busy: true, error: '', draft: '', messages, scrollTarget: 'chat-bottom' }); this.saveDraft();
    try {
      const context = []; let bytes = 0;
      for (const message of messages.slice(-20).reverse()) {
        const cost = unescape(encodeURIComponent(message.content)).length;
        if (bytes + cost > 50000) break;
        context.unshift({ role: message.role, content: message.content }); bytes += cost;
      }
      const result = await store.agentReply(context);
      if (!result || typeof result.reply !== 'string' || !result.reply.trim()) throw new Error('智能体未返回有效回复，请重试');
      if (!current()) return;
      messages.push({ id: 'a-' + Date.now(), role: 'assistant', content: result.reply });
      const recent = messages.slice(-60);
      this.saveConversation(recent);
      if (!this.unloaded) this.setData({ messages: recent, scrollTarget: 'chat-bottom' });
    } catch (error) {
      if (current()) {
        wx.setStorageSync(this.historyKey + '-draft', content);
        if (!this.unloaded) this.setData({ messages: messages.slice(0, -1), draft: content, error: error.message + '，问题已保留，可再次发送。' });
      }
    } finally { if (current() && !this.unloaded) this.setData({ busy: false }); }
  },
});
