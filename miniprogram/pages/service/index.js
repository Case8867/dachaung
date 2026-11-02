const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { order: null, loading: true, error: '', demo: ui.demo, busy: false },
  onLoad(options) { this.id = options.id; }, onShow() { this.refresh(); },
  refresh() { ui.load(this, 'order', async () => { const order = await store.getOrder(this.id); if (!order) return order; const events = order.events || []; return { ...order, arrived: events.some(x => x.title === '到达医院'), started: events.some(x => x.title === '开始陪诊') }; }); },
  record(e) { const title = e.currentTarget.dataset.title; if (this.data.busy) return; this.setData({ busy: true }); store.addServiceEvent(this.id, title).then(() => { wx.showToast({ title: ui.demo ? '演示记录已保存' : '已记录' }); this.refresh(); }).catch(ui.notify).finally(() => this.setData({ busy: false })); },
});
