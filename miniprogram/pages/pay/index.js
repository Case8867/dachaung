const store = require('../../utils/store');
const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');

Page({
  data: { id: '', type: 'order', order: null, quote: null, loading: true, error: '', busy: false, method: 'self', remaining: 0, family: null, familyOptions: [], selectedFamily: '', familyLabel: '' },
  onLoad(options) { this.id = options.id || ''; this.setData({ type: options.type === 'upgrade' ? 'upgrade' : 'order' }); },
  onShow() { this.refresh(); this.startTimer(); },
  onHide() { this.stopTimer(); },
  onUnload() { this.stopTimer(); },
  async refresh() {
    this.setData({ loading: true, error: '' });
    try {
      const order = presentation.order(await store.getOrder(this.id));
      if (this.data.type === 'upgrade') {
        const quote = await store.upgradeQuote(this.id);
        this.setData({ order, quote, loading: false, method: 'self' });
        return;
      }
      const status = await store.orderPaymentStatus(this.id).catch(() => null);
      this.setData({
        order,
        loading: false,
        remaining: status && status.remainingSeconds ? status.remainingSeconds : 0,
        method: order.paymentStatus === 'PAID' ? 'done' : this.data.method,
      });
      if (order.paymentStatus !== 'PAID') this.loadFamilyOptions();
    } catch (error) { this.setData({ error: error.message, loading: false }); }
  },
  async loadFamilyOptions() {
    try {
      const patients = await store.listPatients();
      const mine = patients.filter(item => item.owned);
      const options = [];
      for (const profile of mine) {
        const rows = await store.listAuthorizations(profile.id).catch(() => []);
        rows.filter(row => row.permissionCode === 'FAMILY_ORDER_PAY' && row.status === 'active')
          .forEach(row => options.push({ id: row.granteeUserId, label: row.granteeName, patientId: profile.id }));
      }
      this.setData({
        familyOptions: options,
        selectedFamily: options[0] ? options[0].id : '',
        familyLabel: options[0] ? options[0].label : '',
      });
    } catch (error) { this.setData({ familyOptions: [] }); }
  },
  startTimer() {
    this.stopTimer();
    this.timer = setInterval(() => {
      if (this.data.remaining <= 0) return;
      this.setData({ remaining: this.data.remaining - 1 });
    }, 1000);
  },
  stopTimer() { if (this.timer) { clearInterval(this.timer); this.timer = null; } },
  method(e) { this.setData({ method: e.currentTarget.dataset.value }); },
  pickFamily(e) {
    const item = this.data.familyOptions.find(option => option.id === e.detail.item.id);
    if (item) this.setData({ selectedFamily: item.id, familyLabel: item.label });
  },
  async pay() {
    if (this.data.busy) return;
    this.setData({ busy: true });
    try {
      const result = this.data.type === 'upgrade'
        ? await store.payUpgrade(this.id)
        : await store.payOrder(this.id);
      await this.settle(result);
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async requestFamily() {
    if (this.data.busy || !this.data.selectedFamily) return;
    this.setData({ busy: true });
    try {
      const request = await store.createFamilyPaymentRequest(this.id, this.data.selectedFamily);
      this.setData({ family: request, method: 'family-pending' });
      wx.showToast({ title: '已通知家属代付' });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async payFamily() {
    if (this.data.busy || !this.data.family) return;
    this.setData({ busy: true });
    try { await this.settle(await store.payFamilyPaymentRequest(this.data.family.id)); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  async settle(result) {
    if (result && result.mock && result.mockCallback) {
      // mock 通道：把服务端给的回调体回传，走真实的校验/幂等/状态迁移流程
      await store.mockPayCallback(result.mockCallback);
    } else if (result && result.payParams) {
      await new Promise((resolve, reject) => wx.requestPayment({ ...result.payParams, success: resolve, fail: reject }));
    }
    if (this.data.type === 'upgrade') {
      wx.showToast({ title: '差价支付成功' });
      setTimeout(() => this.back(), 600);
      return;
    }
    const status = await store.orderPaymentStatus(this.id).catch(() => null);
    if (status && status.paymentStatus === 'PAID') {
      wx.showToast({ title: '支付成功' });
      setTimeout(() => this.back(), 600);
      return;
    }
    wx.showToast({ title: '支付结果确认中，请稍后刷新' });
    this.refresh();
  },
  back() { wx.redirectTo({ url: '/pages/detail/index?id=' + encodeURIComponent(this.id) }); },
});
