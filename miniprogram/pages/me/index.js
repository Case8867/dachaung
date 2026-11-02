const ui = require('../../utils/ui');
Page({
  data: { role: 'elder', demo: ui.demo },
  onShow() { this.setData({ role: ui.role() }); },
  chooseRole(e) { if (!ui.demo) return; getApp().setRole(e.currentTarget.dataset.role); this.setData({ role: e.currentTarget.dataset.role }); },
  go(e) { ui.open(e.currentTarget.dataset.url); },
  login() { if (ui.demo) return; wx.login({ success: async res => { try { const session = await require('../../utils/api').bootstrap(res.code); if (!session || !session.token || !['elder', 'family', 'guide'].includes(session.role)) throw new Error('服务端登录响应无效'); wx.setStorageSync('sessionToken', session.token); wx.setStorageSync('sessionRole', session.role); getApp().globalData.role = session.role; this.setData({ role: session.role }); wx.showToast({ title: '登录成功' }); } catch (error) { ui.notify(error); } }, fail: ui.notify }); },
});
