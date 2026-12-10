const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');

Page({
  data: { orders: [], invitations: [], loading: true, error: '', demo: ui.demo, busy: false },
  onShow() { this.refresh(); },
  refresh() {
    ui.load(this, 'orders', async () => {
      const orders = await store.listAvailableOrders();
      return orders.map(order => ({ ...presentation.order(order), serviceItemsText: (order.serviceItems || []).join('、') }));
    });
    this.loadInvitations();
  },
  async loadInvitations() {
    try {
      const invitations = await store.listInvitations();
      this.setData({ invitations: invitations.filter(item => item.status === 'INVITED') });
    } catch (error) { this.setData({ invitations: [] }); }
  },
  detail(e) { ui.open('/pages/detail/index?id=' + e.currentTarget.dataset.id); },
  async respondInvitation(e) {
    const { id, action } = e.currentTarget.dataset;
    if (this.data.busy) return;
    this.setData({ busy: true });
    try {
      if (action === 'accept') await store.acceptInvitation(id);
      else await store.rejectInvitation(id);
      wx.showToast({ title: action === 'accept' ? '已接受邀请' : '已拒绝邀请' });
      this.refresh();
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
});
