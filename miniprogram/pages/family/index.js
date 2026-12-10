const store = require('../../utils/store');
const ui = require('../../utils/ui');

const PERMISSIONS = [
  { code: 'FAMILY_ORDER_CREATE', label: '代为预约' },
  { code: 'FAMILY_ORDER_PAY', label: '订单费用代付' },
  { code: 'FAMILY_HEALTH_VIEW', label: '健康信息查看' },
  { code: 'FAMILY_AI_PROFILE_READ', label: 'AI 健康资料读取' },
  { code: 'FAMILY_DAILY_REPORT', label: '健康日报订阅' },
  { code: 'FAMILY_RECORD_MANAGE', label: '健康档案管理' },
  { code: 'FAMILY_MEDICATION_MANAGE', label: '用药计划管理' },
  { code: 'FAMILY_RISK_NOTICE', label: '风险通知' },
];

function inviteToken(value) {
  const raw = String(value || '');
  const match = raw.match(/[?&](?:scene|token)=([^&#]+)/);
  const token = match ? decodeURIComponent(match[1]) : raw;
  return /^[A-Za-z0-9_-]{16,32}$/.test(token) ? token : '';
}

Page({
  data: { incoming: [], outgoing: [], loading: true, busy: false, phone: '', foundTarget: null, verifiedPhone: '', invite: null, inviteImagePath: '', error: '', editing: false, authorizations: [], authPatients: [] },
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
      this.loadAuthorizations();
    } catch (error) { if (this.refreshGeneration === generation) this.setData({ error: error.message, loading: false }); }
  },
  async loadAuthorizations() {
    try {
      const profiles = (await store.listPatients()).filter(profile => profile.owned);
      const groups = await Promise.all(profiles.map(profile =>
        store.listAuthorizations(profile.id)
          .then(rows => rows.map(row => {
            const expiryText = row.expiresAt ? '有效期至 ' + String(row.expiresAt).slice(0, 10) : '长期有效';
            const statusText = row.status === 'active' ? '生效中' : row.status === 'expired' ? '已过期' : '已撤销';
            return { ...row, patientName: profile.name, patientId: profile.id, expiryText, statusText };
          }))
          .catch(() => [])
      ));
      this.setData({ authPatients: profiles, authorizations: groups.reduce((all, rows) => all.concat(rows), []) });
    } catch (error) { this.setData({ authPatients: [], authorizations: [] }); }
  },
  pick(list) {
    return new Promise((resolve, reject) => {
      wx.showActionSheet({ itemList: list.map(item => item.label), success: result => resolve(list[result.tapIndex]), fail: reject });
    });
  },
  async grantAuthorization() {
    if (this.data.busy) return;
    const profiles = this.data.authPatients || [];
    const family = (this.data.outgoing || []).filter(item => item.state === 'active');
    if (!profiles.length) return ui.notify(new Error('还没有可授权的就诊人'));
    if (!family.length) return ui.notify(new Error('请先绑定家人并等对方确认'));
    this.setData({ busy: true });
    try {
      const patient = profiles.length === 1 ? profiles[0]
        : await this.pick(profiles.map(item => ({ ...item, label: item.isSelf ? '本人档案' : item.name })));
      const target = await this.pick(family);
      const permission = await this.pick(PERMISSIONS);
      const expiry = await this.pick([
        { id: 0, label: '长期有效' },
        { id: 7, label: '7 天后到期' },
        { id: 30, label: '30 天后到期' },
        { id: 90, label: '90 天后到期' },
      ]);
      const payload = { granteeUserId: target.userId, permissionCode: permission.code };
      if (expiry.id > 0) {
        const local = new Date(Date.now() + expiry.id * 86400000 + 8 * 3600000);
        payload.expiresAt = local.toISOString().slice(0, 10);
      }
      await store.grantAuthorization(patient.id, payload);
      wx.showToast({ title: '授权成功' });
      this.loadAuthorizations();
    } catch (error) { if (!/cancel/.test(error.errMsg || '')) ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  revokeAuthorization(e) {
    const { id, patient } = e.currentTarget.dataset;
    if (this.data.busy) return;
    wx.showModal({ title: '撤销授权', content: '撤销后对方立即失去该权限，已产生的记录保留。', success: async result => {
      if (!result.confirm) return;
      this.setData({ busy: true });
      try { await store.revokeAuthorization(patient, id); wx.showToast({ title: '已撤销' }); this.loadAuthorizations(); }
      catch (error) { ui.notify(error); }
      finally { this.setData({ busy: false }); }
    } });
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
