const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
const meeting = require('../../utils/meeting');
const session = () => require('../../config').mode === 'demo' ? ui.role() : wx.getStorageSync('sessionToken');
Page({
  data: { order: null, loading: true, error: '', role: 'user', demo: ui.demo, busy: false, meetingEditing: false, meetingDraft: { type: '', detail: '' } },
  onLoad(options) { this.id = options.id; },
  onShow() { this.hidden = false; this.epoch = (this.epoch || 0) + 1; this.setData({ role: ui.role(), busy: false, meetingEditing: false }); this.refresh(); },
  onHide() { this.stop(); }, onUnload() { this.stop(); },
  stop() { this.hidden = true; this.epoch = (this.epoch || 0) + 1; this.loadGeneration = (this.loadGeneration || 0) + 1; },
  refresh() {
    this.setData({ meetingEditing: false });
    ui.load(this, 'order', async () => {
      const order = await store.getOrder(this.id); if (!order) return order;
      const guide = ui.role() === 'guide', actions = order.actions || {}, permissions = order.permissions || {}, active = order.statusCode ? ['WAIT_SERVICE', 'IN_SERVICE'].includes(order.statusCode) : false;
      const confirmedBy = order.meeting && order.meeting.confirmedBy || [];
      const agreed = confirmedBy.includes('user') && confirmedBy.includes('guide');
      const meetingStatus = !order.meeting ? '尚未约定见面地点' : agreed ? '双方已确认' : order.statusCode === 'WAIT_PROVIDER' ? '等待接单后双方确认' : !active && order.statusCode !== 'WAIT_PAYMENT' ? '未完成双方确认' : confirmedBy.includes(ui.role()) ? '等待对方确认' : '请核对并确认地点';
      const view = presentation.order(order);
      return { ...view,
        hospitalBranchName: order.hospitalBranchName || (order.hospitalLocation && order.hospitalLocation.branchName) || '',
        serviceItemsText: (order.serviceItems || []).join('、'),
        meetingText: meeting.summary(order.meeting), meetingStatus, meetingAgreed: agreed,
        contactName: guide ? order.customerName || '下单客户' : order.guideName || '等待平台匹配',
        canCall: permissions.canCall === true && !!order.guideId,
        canEditMeeting: permissions.canEditMeeting === true,
        canConfirmMeeting: permissions.canConfirmMeeting === true,
        canPay: actions.canPay === true,
        canCancel: actions.canCancel === true,
        canAccept: actions.canAccept === true && guide,
        canService: actions.canService === true && guide,
        canReview: actions.canReview === true && !guide && !order.review,
        canConfirmCompletion: actions.canConfirmCompletion === true && !guide,
        canChat: actions.canChat === true,
        canRematch: actions.canRematch === true,
        canUpgrade: actions.canUpgrade === true,
        canComplain: actions.canComplain === true,
        canPickup: actions.canPickup === true,
        orderMapMarkers: order.hospitalLocation ? [{
          id: 0, latitude: order.hospitalLocation.latitude, longitude: order.hospitalLocation.longitude,
          width: 28, height: 34, callout: { content: order.hospital, display: 'ALWAYS', padding: 6, borderRadius: 6 },
        }] : [],
      };
    });
  },
  accept() { this.change(() => store.acceptOrder(this.id), '接单成功'); },
  openHospitalMap() {
    const loc = this.data.order && this.data.order.hospitalLocation;
    if (!loc) return;
    wx.openLocation({
      latitude: loc.latitude, longitude: loc.longitude, scale: 16,
      name: this.data.order.hospital, address: this.data.order.hospital,
      fail: () => ui.notify(new Error('暂时无法打开微信地图')),
    });
  },
  cancel() { wx.showModal({ title: '取消订单', content: '确定取消这笔陪诊订单吗？', success: res => { if (res.confirm) this.change(() => store.cancelOrder(this.id), '订单已取消'); } }); },
  async change(fn, title) {
    if (this.data.busy) return;
    const epoch = this.epoch, token = session();
    const current = () => !this.hidden && epoch === this.epoch && token === session();
    this.setData({ busy: true });
    try { await fn(); if (current()) { wx.showToast({ title }); this.refresh(); } }
    catch (error) { if (current()) { ui.notify(error); if (error.statusCode === 409 || /地点已更新/.test(error.message)) this.refresh(); } }
    finally { if (current()) this.setData({ busy: false }); }
  },
  pay() { ui.open('/pages/pay/index?id=' + encodeURIComponent(this.id)); },
  confirmCompletion() {
    wx.showModal({ title: '确认完成', content: '确认本次陪诊已完成？确认后平台将发起结算。', success: result => { if (result.confirm) this.change(() => store.confirmCompletion(this.id), '已确认完成'); } });
  },
  rematch() {
    wx.showModal({
      title: '重新匹配陪诊师',
      content: '原订单编号与支付记录保留，将重新开放给其他陪诊师接单。',
      success: result => { if (result.confirm) this.change(() => store.rematchOrder(this.id), '已重新匹配'); },
    });
  },
  upgrade() {
    if (this.data.busy) return;
    this.setData({ busy: true });
    store.upgradeQuote(this.id)
      .then(quote => {
        this.setData({ busy: false });
        wx.showModal({
          title: '升级全程陪诊',
          content: `需补差价 ¥${(quote.diffCents / 100).toFixed(2)}，支付成功后解锁检查陪同与报告交接。`,
          confirmText: '去支付',
          success: result => { if (result.confirm) ui.open('/pages/pay/index?id=' + encodeURIComponent(this.id) + '&type=upgrade'); },
        });
      })
      .catch(error => { this.setData({ busy: false }); ui.notify(error); });
  },
  complain() {
    const types = [
      { id: 'service_quality', label: '服务态度/质量' },
      { id: 'late', label: '迟到或未按时到达' },
      { id: 'medication', label: '药品未收到 / 取药问题' },
      { id: 'fee', label: '费用问题' },
      { id: 'other', label: '其他问题' },
    ];
    wx.showActionSheet({
      itemList: types.map(item => item.label),
      success: picked => {
        const type = types[picked.tapIndex];
        wx.showModal({
          title: type.label,
          editable: true,
          placeholderText: '描述具体情况，客服会联系核实',
          success: async result => {
            if (!result.confirm) return;
            const description = String(result.content || '').trim();
            if (description.length < 5) return ui.notify(new Error('请补充至少 5 个字的说明'));
            this.setData({ busy: true });
            try {
              await store.createComplaint(this.id, { complaintType: type.id, description });
              wx.showToast({ title: '已提交，客服会尽快联系' });
              this.refresh();
            } catch (error) { ui.notify(error); }
            finally { this.setData({ busy: false }); }
          },
        });
      },
    });
  },
  editMeeting() {
    if (this.data.busy || !this.data.order || !this.data.order.canEditMeeting) return;
    const value = this.data.order.meeting;
    this.meetingRevision = value ? value.revision : 0;
    this.setData({ meetingEditing: true, meetingDraft: { type: value ? value.type : '', detail: value ? value.detail : '' } });
  },
  meeting(e) { this.setData({ meetingDraft: e.detail.value }); },
  closeMeeting() { if (!this.data.busy) this.setData({ meetingEditing: false }); },
  saveMeeting() {
    if (this.data.busy || !this.data.meetingEditing || !this.data.order.canEditMeeting) return;
    const error = meeting.validate(this.data.meetingDraft); if (error) return ui.notify(new Error(error));
    const existing = this.data.order.meeting, draft = this.data.meetingDraft;
    if (existing && existing.type === draft.type && existing.detail === draft.detail.trim()) return this.refresh();
    return this.change(() => store.updateMeeting(this.id, { ...draft, expectedRevision: this.meetingRevision }), '地点已保存');
  },
  confirmMeeting() { if (this.data.order && this.data.order.canConfirmMeeting) return this.change(() => store.confirmMeeting(this.id, this.data.order.meeting.revision), '已确认见面地点'); },
  go(e) { ui.open(e.currentTarget.dataset.url + '?id=' + this.id); },
  chat() { ui.open('/pages/chat/index?id=' + encodeURIComponent(this.id)); },
});
