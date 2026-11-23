const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
Page({ data: { orders: [], loading: true, error: '', demo: ui.demo }, onShow() { this.refresh(); }, refresh() { ui.load(this, 'orders', async () => (await store.listAvailableOrders()).map(order => ({ ...presentation.order(order), serviceItemsText: (order.serviceItems || []).join('、') }))); }, detail(e) { ui.open('/pages/detail/index?id=' + e.currentTarget.dataset.id); } });
