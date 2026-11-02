const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { family: [], loading: true, error: '', demo: ui.demo },
  onShow() { this.refresh(); }, refresh() { ui.load(this, 'family', store.listFamily); },
  invite() { if (ui.demo) return wx.showModal({ title: '演示模式', content: '跨设备邀请与授权需要后端记录和双方确认。', showCancel: false }); wx.showModal({ title: '家庭邀请', content: '请先确认后端已实现邀请、双方确认与撤销权限接口。', showCancel: false }); },
});
