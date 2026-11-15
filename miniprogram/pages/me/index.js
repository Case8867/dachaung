const ui = require('../../utils/ui');
Page({
  data: { role: 'elder', demo: ui.demo, loggedIn: false, busy: false },
  onShow() { this.setData({ role: ui.role(), loggedIn: !!wx.getStorageSync('sessionToken') }); },
  chooseRole(e) { if (!ui.demo) return; getApp().setRole(e.currentTarget.dataset.role); this.setData({ role: e.currentTarget.dataset.role }); },
  go(e) { ui.open(e.currentTarget.dataset.url); },
  login() { if (ui.demo || this.data.busy) return; this.setData({ busy: true }); wx.login({ success: async res => { try { const session = await require('../../utils/api').bootstrap(res.code); if (!session || !session.token || !['elder', 'family', 'guide'].includes(session.role)) throw new Error('服务端登录响应无效'); wx.setStorageSync('sessionToken', session.token); wx.setStorageSync('sessionRole', session.role); getApp().globalData.role = session.role; this.setData({ role: session.role, loggedIn: true }); wx.showToast({ title: '登录成功' }); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } }, fail: error => { ui.notify(error); this.setData({ busy: false }); } }); },
  async logout() { if (this.data.busy) return; this.setData({ busy: true }); try { await require('../../utils/api').request('/auth/logout', 'POST'); } catch (error) { if (!/登录/.test(error.message)) { ui.notify(error); this.setData({ busy: false }); return; } } const token = wx.getStorageSync('sessionToken'); wx.removeStorageSync('agentHistory-session-' + String(token || '').slice(-12)); wx.removeStorageSync('sessionToken'); wx.removeStorageSync('sessionRole'); getApp().globalData.role = 'elder'; this.setData({ role: 'elder', loggedIn: false, busy: false }); wx.showToast({ title: '已退出登录' }); },
});
