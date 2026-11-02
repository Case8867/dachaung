const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { family: [], loading: true, error: '', demo: ui.demo, selectedId: '', busy: false },
  onLoad(options) { this.recordId = options.id; ui.load(this, 'family', async () => (await store.listFamily()).filter(x => x.status === 'confirmed')); },
  select(e) { this.setData({ selectedId: e.currentTarget.dataset.id }); },
  submit() { if (ui.demo) return ui.notify(new Error('本机演示不能跨设备分享')); if (!this.data.selectedId) return ui.notify(new Error('请选择接收人')); wx.showModal({ title: '确认分享', content: '此人将在 7 天内访问这份资料。确定继续吗？', success: async res => { if (!res.confirm) return; this.setData({ busy: true }); try { await store.createGrant(this.recordId, { recipientId: this.data.selectedId, expiresInDays: 7 }); wx.showToast({ title: '分享成功' }); wx.navigateBack(); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } } }); },
});
