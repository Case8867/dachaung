const ui = require('../../utils/ui');
const store = require('../../utils/store');
const location = require('../../utils/location');
const account = require('../../utils/account');
Page({
  data: { role: 'user', loggedIn: false, busy: false, cityLabel: '', userName: '', maskedPhone: '', conversations: [], showConversations: false },
  onShow() { ui.syncTab(this, 2); const session = account.current(); this.setData({ role: session.role, loggedIn: session.loggedIn, userName: session.user.name || (session.role === 'guide' ? '陪诊师' : '我的账号'), maskedPhone: session.user.maskedPhone || '', cityLabel: location.get().city, ...(!session.loggedIn ? { conversations: [], showConversations: false } : {}) }); if (this.data.showConversations) this.loadConversations(); },
  openConversations() { if (!this.data.loggedIn) return this.login(); this.setData({ showConversations: true }); this.loadConversations(); },
  closeConversations() { this.setData({ showConversations: false }); },
  loadConversations() { ui.load(this, 'conversations', store.listConversations); },
  chat(e) { ui.open('/pages/chat/index?id=' + encodeURIComponent(e.currentTarget.dataset.id)); },
  go(e) { const url = e.currentTarget.dataset.url; if (!this.data.loggedIn && !['/pages/location/index', '/pages/messages/index'].includes(url)) return ui.open('/pages/login/index?next=' + encodeURIComponent(url)); ui.open(url); },
  login() { if (!this.data.busy) ui.open('/pages/login/index'); },
  async logout() { if (this.data.busy) return; this.setData({ busy: true }); try { await account.logout(); this.onShow(); wx.showToast({ title: '已退出登录' }); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
});
