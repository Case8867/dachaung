const store = require('../../utils/store');
const ui = require('../../utils/ui');
const location = require('../../utils/location');
Page({
  data: { role: 'elder', orders: [], loading: true, error: '', demo: ui.demo, cityLabel: '' },
  onShow() { this.setData({ role: ui.role(), cityLabel: location.get().city }); ui.load(this, 'orders', store.listOrders); },
  city() { ui.open('/pages/location/index'); },
  go(e) { const url = e.currentTarget.dataset.url; ui.open(this.data.role === 'guide' && url === '/pages/form/index' ? '/pages/square/index' : url); },
  retry() { ui.load(this, 'orders', store.listOrders); },
});
