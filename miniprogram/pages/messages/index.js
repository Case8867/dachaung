const store = require('../../utils/store');
const ui = require('../../utils/ui');
Page({
  data: { messages: [], conversations: [], draft: '', busy: false, error: '', conversationError: '', demo: ui.demo, scrollTarget: '', quick: ['就诊前需要准备什么？', '如何预约陪诊师？', '如何选择医院和科室？'] },
  onShow() { const session = ui.demo ? ui.role() : wx.getStorageSync('sessionToken'); const changed = this.session !== session; this.session = session; this.active = true; this.role = ui.role(); this.historyKey = ui.demo ? 'agentHistory-' + this.role : 'agentHistory-session-' + String(wx.getStorageSync('sessionToken') || '').slice(-12); this.setData({ messages: wx.getStorageSync(this.historyKey) || [], error: '', ...(changed ? { busy: false, draft: '', conversations: [] } : {}) }); this.refreshConversations(); },
  onHide() { this.active = false; }, onUnload() { this.active = false; },
  async refreshConversations() { const session = this.session; try { const conversations = await store.listConversations(); if (this.active && this.session === session) this.setData({ conversations, conversationError: '' }); } catch (error) { if (this.active && this.session === session) this.setData({ conversationError: error.message }); } },
  input(e) { this.setData({ draft: e.detail.value }); },
  quick(e) { this.setData({ draft: e.currentTarget.dataset.text }); this.send(); },
  async send() {
    const content = this.data.draft.trim(); if (this.data.busy || !content) return;
    if (content.length > 1000) return ui.notify(new Error('消息不能超过 1000 字'));
    const historyKey = this.historyKey, role = this.role, session = this.session;
    const messages = [...this.data.messages, { id: 'u-' + Date.now(), role: 'user', content }];
    this.setData({ busy: true, error: '', draft: '', messages, scrollTarget: 'chat-bottom' });
    try {
      const context = []; let bytes = 0; for (const m of messages.slice(-20).reverse()) { const cost = unescape(encodeURIComponent(m.content)).length; if (bytes + cost > 50000) break; context.unshift({ role: m.role, content: m.content }); bytes += cost; }
      const result = await store.agentReply(context);
      if (!result || typeof result.reply !== 'string' || !result.reply.trim()) throw new Error('智能体未返回有效回复，请重试');
      if (ui.role() !== role || session !== (ui.demo ? ui.role() : wx.getStorageSync('sessionToken'))) return;
      messages.push({ id: 'a-' + Date.now(), role: 'assistant', content: result.reply });
      wx.setStorageSync(historyKey, messages.slice(-60));
      this.setData({ messages: messages.slice(-60), scrollTarget: 'chat-bottom' });
    } catch (error) { if (ui.role() === role && session === (ui.demo ? ui.role() : wx.getStorageSync('sessionToken'))) this.setData({ messages: messages.slice(0, -1), draft: content, error: error.message + '，内容已保留，可再次发送。' }); }
    finally { if (this.session === session) this.setData({ busy: false }); }
  },
  chat(e) { ui.open('/pages/chat/index?id=' + encodeURIComponent(e.currentTarget.dataset.id)); },
  directory() { ui.open('/pages/directory/index?tab=guides'); },
});
