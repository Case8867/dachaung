const store = require('../../utils/store');
const ui = require('../../utils/ui');

function inviteToken(value) {
  const raw = String(value || '');
  const match = raw.match(/[?&](?:scene|token)=([^&#]+)/);
  const token = match ? decodeURIComponent(match[1]) : raw;
  return /^[A-Za-z0-9_-]{16,32}$/.test(token) ? token : '';
}

Page({
  data: { incoming: [], outgoing: [], loading: true, busy: false, phone: '', foundTarget: null, verifiedPhone: '', invite: null, inviteImagePath: '', error: '', editing: false },
  edit() { this.setData({ editing: true }); },
  closeForm() { this.setData({ editing: false, inviteImagePath: '', foundTarget: null }); },
  closeInvite() { this.setData({ inviteImagePath: '' }); },
  onLoad(options) { this.inviteOnShow = inviteToken(options.scene || options.token); },
  onShow() {
    this.refresh();
    if (this.inviteOnShow) { const token = this.inviteOnShow; this.inviteOnShow = ''; this.redeem(token); }
  },
  async refresh() {
    const generation = (this.refreshGeneration || 0) + 1; this.refreshGeneration = generation;
    this.setData({ loading: true, error: '' });
    try {
      const result = await store.listBindings();
      if (this.refreshGeneration !== generation) return;
      this.setData({ incoming: result.incoming || [], outgoing: result.outgoing || [], verifiedPhone: wx.getStorageSync('verifiedPhone') || '', loading: false });
    } catch (error) { if (this.refreshGeneration === generation) this.setData({ error: error.message, loading: false }); }
  },
  phoneInput(e) { this.setData({ phone: e.detail.value, foundTarget: null }); },
  async verifyPhone(e) {
    const code = e.detail && e.detail.code;
    if (!code) return ui.notify(new Error('手机号授权未完成'));
    if (this.data.busy) return;
    this.setData({ busy: true });
    try {
      const result = await store.verifyPhoneNumber(code);
      wx.setStorageSync('verifiedPhone', result.maskedPhone);
      this.setData({ verifiedPhone: result.maskedPhone });
      wx.showToast({ title: '手机号已验证' });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async lookupPhone() {
    const phone = this.data.phone.trim();
    if (!phone || this.data.busy) return;
    this.setData({ busy: true, foundTarget: null });
    try { this.setData({ foundTarget: await store.lookupBindingPhone(phone) }); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async createBinding() {
    const target = this.data.foundTarget;
    if (!target || this.data.busy) return;
    this.setData({ busy: true });
    try {
      await store.createBinding(target.id);
      this.setData({ foundTarget: null, phone: '' });
      wx.showToast({ title: '绑定请求已发送' });
      this.refresh();
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  scan() {
    wx.scanCode({ onlyFromCamera: false, scanType: ['qrCode'], success: result => {
      const token = inviteToken(result.path || result.scene || result.result);
      if (!token) return ui.notify(new Error('二维码中没有有效绑定码'));
      this.redeem(token);
    }, fail: error => { if (!/cancel/.test(error.errMsg || '')) ui.notify(new Error('二维码读取失败')); } });
  },
  async redeem(token) {
    if (this.data.busy) return;
    this.setData({ busy: true });
    try {
      const target = await store.redeemBindingInvite(token);
      this.setData({ foundTarget: target, phone: '' });
      wx.showToast({ title: '已找到账号，请确认发起绑定' });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async showInvite() {
    if (this.data.busy) return;
    this.setData({ busy: true, invite: null, inviteImagePath: '' });
    try {
      const invite = await store.createBindingInvite();
      const imagePath = wx.env.USER_DATA_PATH + '/binding-' + Date.now() + '.png';
      await new Promise((resolve, reject) => wx.getFileSystemManager().writeFile({ filePath: imagePath, data: invite.qrBase64, encoding: 'base64', success: resolve, fail: reject }));
      this.setData({ invite, inviteImagePath: imagePath });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async respond(e) {
    const { id, action } = e.currentTarget.dataset;
    if (this.data.busy) return;
    this.setData({ busy: true });
    try { await store.respondBinding(id, action); wx.showToast({ title: action === 'accept' ? '绑定已确认' : action === 'reject' ? '已拒绝请求' : '绑定已解除' }); await this.refresh(); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
});
