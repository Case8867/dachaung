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
  refresh() { this.setData({ meetingEditing: false }); ui.load(this, 'order', async () => {
    const order = await store.getOrder(this.id); if (!order) return order;
    const guide = ui.role() === 'guide', permissions = order.permissions || {}, active = ['accepted', 'serving'].includes(order.status);
    const confirmedBy = order.meeting && order.meeting.confirmedBy || [];
    const agreed = confirmedBy.includes('user') && confirmedBy.includes('guide');
    const meetingStatus = !order.meeting ? '尚未约定见面地点' : agreed ? '双方已确认' : order.status === 'pending' ? '等待接单后双方确认' : !active ? '未完成双方确认' : confirmedBy.includes(ui.role()) ? '等待对方确认' : '请核对并确认地点';
    return { ...presentation.order(order), serviceItemsText: (order.serviceItems || []).join('、'),
      meetingText: meeting.summary(order.meeting), meetingStatus, meetingAgreed: agreed,
      contactName: guide ? order.customerName || '下单客户' : order.guideName || '等待平台匹配',
      canCall: permissions.canCall === true && active && !!order.guideId,
      canEditMeeting: permissions.canEditMeeting === true && (active || !guide && order.status === 'pending'),
      canConfirmMeeting: permissions.canConfirmMeeting === true && active && !!order.meeting,
      canAccept: guide && order.status === 'pending', canService: guide && active, canCancel: !guide && ['pending', 'accepted'].includes(order.status), canReview: !guide && order.status === 'completed' && !order.review };
  }); },
  accept() { this.change(() => store.acceptOrder(this.id), '接单成功'); },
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
