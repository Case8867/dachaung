const store = require('../../utils/store');
const ui = require('../../utils/ui');
const location = require('../../utils/location');
const presentation = require('../../utils/presentation');
Page({
  data: { role: 'user', orders: [], loading: true, error: '', demo: ui.demo, cityLabel: '' },
  onShow() { ui.syncTab(this, 0); this.setData({ role: ui.role(), cityLabel: location.get().city }); this.retry(); },
  city() { ui.open('/pages/location/index'); },
  go(e) { const url = e.currentTarget.dataset.url; ui.open(this.data.role === 'guide' && url === '/pages/form/index' ? '/pages/square/index' : url); },
  retry() { ui.load(this, 'orders', async () => (await store.listOrders()).map(presentation.order)); },
  ask() { ui.open('/pages/messages/index?question=' + encodeURIComponent('第一次陪诊，需要准备什么？')); },
});
