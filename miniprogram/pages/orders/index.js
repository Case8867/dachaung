const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { orders: [], loading: true, error: '', demo: ui.demo, role: 'elder', filter: 'all' },
  onShow() { this.setData({ role: ui.role() }); this.refresh(); },
  refresh() { ui.load(this, 'orders', store.listOrders); },
  filter(e) { this.setData({ filter: e.currentTarget.dataset.value }); },
  detail(e) { ui.open('/pages/detail/index?id=' + e.currentTarget.dataset.id); },
  create() { ui.open('/pages/form/index'); },
});
