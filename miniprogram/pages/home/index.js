const store = require('../../utils/store');
const ui = require('../../utils/ui');
Page({
  data: { role: 'elder', orders: [], loading: true, error: '', demo: ui.demo },
  onShow() { this.setData({ role: ui.role() }); ui.load(this, 'orders', store.listOrders); },
  go(e) { const url = e.currentTarget.dataset.url; ui.open(this.data.role === 'guide' && url === '/pages/form/index' ? '/pages/square/index' : url); },
  retry() { ui.load(this, 'orders', store.listOrders); },
});
