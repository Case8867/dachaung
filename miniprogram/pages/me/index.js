const ui = require('../../utils/ui');
const store = require('../../utils/store');
const location = require('../../utils/location');
Page({
  data: { role: 'user', demo: ui.demo, loggedIn: false, busy: false, cityLabel: '', conversations: [], showConversations: false },
  onShow() { ui.syncTab(this, 2); this.setData({ role: ui.role(), loggedIn: !!wx.getStorageSync('sessionToken'), cityLabel: location.get().city }); if (this.data.showConversations) this.loadConversations(); },
  openConversations() { this.setData({ showConversations: true }); this.loadConversations(); },
  closeConversations() { this.setData({ showConversations: false }); },
  loadConversations() { ui.load(this, 'conversations', store.listConversations); },
  chat(e) { ui.open('/pages/chat/index?id=' + encodeURIComponent(e.currentTarget.dataset.id)); },
  chooseRole(e) { if (!ui.demo) return; getApp().setRole(e.currentTarget.dataset.role); this.setData({ role: e.currentTarget.dataset.role }); },
  go(e) { ui.open(e.currentTarget.dataset.url); },
  login() { if (ui.demo || this.data.busy) return; this.setData({ busy: true }); wx.login({ success: async res => { try { const session = await require('../../utils/api').bootstrap(res.code); if (!session || !session.token || !['user', 'guide'].includes(session.role)) throw new Error('服务端登录响应无效'); wx.setStorageSync('sessionToken', session.token); wx.setStorageSync('sessionRole', session.role); getApp().globalData.role = session.role; this.setData({ role: session.role, loggedIn: true }); wx.showToast({ title: '登录成功' }); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } }, fail: error => { ui.notify(error); this.setData({ busy: false }); } }); },
  async logout() { if (this.data.busy) return; this.setData({ busy: true }); try { await require('../../utils/api').request('/auth/logout', 'POST'); } catch (error) { if (!/登录/.test(error.message)) { ui.notify(error); this.setData({ busy: false }); return; } } const token = wx.getStorageSync('sessionToken'), historyKey = 'agentHistory-session-' + String(token || '').slice(-12); ['', '-conversations', '-draft', '-active'].forEach(suffix => wx.removeStorageSync(historyKey + suffix)); wx.removeStorageSync('sessionToken'); wx.removeStorageSync('sessionRole'); getApp().globalData.role = 'user'; this.setData({ role: 'user', loggedIn: false, busy: false, conversations: [], showConversations: false }); wx.showToast({ title: '已退出登录' }); },
});
