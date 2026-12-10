const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');

const FILTERS = [
  { id: 'all', label: '全部' },
  { id: 'WAIT_PROVIDER', label: '待接单' },
  { id: 'WAIT_PAYMENT', label: '待支付' },
  { id: 'WAIT_SERVICE', label: '待服务' },
  { id: 'IN_SERVICE', label: '服务中' },
  { id: 'PENDING_CONFIRM', label: '待确认' },
  { id: 'COMPLETED', label: '已完成' },
  { id: 'CANCELLED', label: '已取消' },
];

Page({
  data: { listing: { orders: [], visible: [] }, loading: true, error: '', demo: ui.demo, role: 'user', filter: 'all', filters: FILTERS },
  onShow() { ui.syncTab(this, 1); this.setData({ role: ui.role() }); this.refresh(); },
  refresh() {
    ui.load(this, 'listing', async () => {
      const orders = (await store.listOrders()).map(presentation.order);
      return { orders, visible: this.data.filter === 'all' ? orders : orders.filter(order => order.statusCode === this.data.filter) };
    });
  },
  filter(e) {
    const filter = e.currentTarget.dataset.value, orders = this.data.listing.orders;
    this.setData({ filter, listing: { orders, visible: filter === 'all' ? orders : orders.filter(order => order.statusCode === filter) } });
  },
  detail(e) { ui.open('/pages/detail/index?id=' + e.currentTarget.dataset.id); },
  create() { ui.open('/pages/form/index'); },
});
