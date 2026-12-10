const store = require('../../utils/store');
const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
Page({
  data: { messages: [], order: null, draft: '', busy: false, loading: true, error: '', demo: ui.demo, scrollTarget: '', closed: false, quick: [], keyboardHeight: 0 },
  onLoad(options) { this.id = options.id; },
  keyboard(e) { this.setData({ keyboardHeight: e.detail.height || 0, scrollTarget: 'chat-bottom' }); },
  onShow() { const session = ui.demo ? ui.role() : wx.getStorageSync('sessionToken'); if (this.session !== session) { this.setData({ messages: [], order: null, draft: '', loading: true }); this.pendingId = ''; } this.session = session; this.active = true; this.epoch = (this.epoch || 0) + 1; this.setData({ quick: ui.role() === 'guide' ? ['您好，已收到您的预约', '我会按订单约定的地点等您', '请携带医保卡和检查资料'] : ['您好，想确认一下陪诊安排', '请核对订单里的见面地点', '我需要轮椅协助'] }); this.refresh(); },
  onHide() { this.stop(); }, onUnload() { this.stop(); },
  stop() { this.active = false; this.epoch++; clearTimeout(this.timer); },
  async refresh() {
    if (!this.active || this.refreshing) return;
    clearTimeout(this.timer); this.refreshing = true; const epoch = this.epoch;
    try { const [rawOrder, messages] = await Promise.all([store.getOrder(this.id), store.listChatMessages(this.id)]); if (this.active && this.epoch === epoch) { if (!rawOrder) throw new Error('订单不存在或无权查看'); const order = presentation.order(rawOrder); const changed = messages.length !== this.data.messages.length; this.setData({ order, messages, closed: ['COMPLETED', 'CANCELLED'].includes(order.statusCode), loading: false, error: '', ...(changed ? { scrollTarget: 'chat-bottom' } : {}) }); } }
    catch (error) { if (this.active && this.epoch === epoch) this.setData({ error: error.message, loading: false }); }
    finally { this.refreshing = false; if (this.active) this.timer = setTimeout(() => this.refresh(), 4000); }
  },
  input(e) { this.pendingId = ''; this.setData({ draft: e.detail.value }); },
  quick(e) { this.pendingId = ''; this.setData({ draft: e.currentTarget.dataset.text }); },
  async send() {
    const content = this.data.draft.trim(); if (this.data.busy || !content || this.data.closed) return;
    this.pendingId = this.pendingId || 'msg-' + Date.now() + '-' + Math.random().toString(36).slice(2);
    this.setData({ busy: true });
    try { const message = await store.sendChatMessage(this.id, content, this.pendingId); this.pendingId = ''; const messages = this.data.messages.some(m => m.id === message.id) ? this.data.messages : [...this.data.messages, message]; this.setData({ draft: '', messages, error: '', scrollTarget: 'chat-bottom' }); }
    catch (error) { this.setData({ error: error.message + '，消息未确认发送，可重试。' }); }
    finally { this.setData({ busy: false }); }
  },
});
