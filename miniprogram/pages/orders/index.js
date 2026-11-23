const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
Page({
  data: { listing: { orders: [], visible: [] }, loading: true, error: '', demo: ui.demo, role: 'user', filter: 'all', filters: [{id:'all',label:'全部'},{id:'pending',label:'待接单'},{id:'accepted',label:'已接单'},{id:'serving',label:'服务中'},{id:'completed',label:'已完成'},{id:'cancelled',label:'已取消'}] },
  onShow() { ui.syncTab(this, 1); this.setData({ role: ui.role() }); this.refresh(); },
  refresh() { ui.load(this, 'listing', async () => { const orders = (await store.listOrders()).map(presentation.order); return { orders, visible: this.data.filter === 'all' ? orders : orders.filter(order => order.status === this.data.filter) }; }); },
  filter(e) { const filter = e.currentTarget.dataset.value, orders = this.data.listing.orders; this.setData({ filter, listing: { orders, visible: filter === 'all' ? orders : orders.filter(order => order.status === filter) } }); },
  detail(e) { ui.open('/pages/detail/index?id=' + e.currentTarget.dataset.id); },
  create() { ui.open('/pages/form/index'); },
});
