const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
Page({
  data: { order: null, loading: true, error: '', role: 'user', demo: ui.demo, busy: false },
  onLoad(options) { this.id = options.id; },
  onShow() { this.setData({ role: ui.role() }); this.refresh(); },
  refresh() { ui.load(this, 'order', async () => { const order = await store.getOrder(this.id); if (!order) return order; const guide = ui.role() === 'guide'; return { ...presentation.order(order), serviceItemsText: (order.serviceItems || []).join('、'), canAccept: guide && order.status === 'pending', canService: guide && ['accepted', 'serving'].includes(order.status), canCancel: !guide && ['pending', 'accepted'].includes(order.status), canReview: !guide && order.status === 'completed' && !order.review }; }); },
  accept() { this.change(() => store.acceptOrder(this.id), '接单成功'); },
  cancel() { wx.showModal({ title: '取消订单', content: '确定取消这笔陪诊订单吗？', success: res => { if (res.confirm) this.change(() => store.cancelOrder(this.id), '订单已取消'); } }); },
  change(fn, title) { if (this.data.busy) return; this.setData({ busy: true }); fn().then(() => { wx.showToast({ title }); this.refresh(); }).catch(ui.notify).finally(() => this.setData({ busy: false })); },
  go(e) { ui.open(e.currentTarget.dataset.url + '?id=' + this.id); },
  chat() { ui.open('/pages/chat/index?id=' + encodeURIComponent(this.id)); },
});
