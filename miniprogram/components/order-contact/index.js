const config = require('../../config');
const store = require('../../utils/store');
const ui = require('../../utils/ui');
const session = () => config.mode === 'demo' ? ui.role() : wx.getStorageSync('sessionToken');
Component({
  properties: { orderId: String, enabled: Boolean },
  data: { busy: false },
  observers: { 'orderId,enabled': function() { this.invalidate(); } },
  lifetimes: { detached() { this.invalidate(); } },
  pageLifetimes: { hide() { this.hidden = true; this.invalidate(); }, show() { this.hidden = false; } },
  methods: {
    invalidate() { this.generation = (this.generation || 0) + 1; this.setData({ busy: false }); },
    async call() {
      if (this.hidden || this.data.busy || !this.properties.enabled || !this.properties.orderId) return;
      const orderId = this.properties.orderId, token = session(), generation = (this.generation || 0) + 1;
      this.generation = generation;
      const current = () => !this.hidden && this.generation === generation && token === session() && this.properties.orderId === orderId && this.properties.enabled;
      this.setData({ busy: true });
      try {
        const contact = await store.getOrderContact(orderId);
        if (!current()) return;
        if (config.mode === 'demo') {
          wx.showModal({ title: '电话联系', content: '当前为演示模式，正式服务中可在这里拨打对方电话。', showCancel: false });
          return;
        }
        if (!contact || contact.demo || typeof contact.phoneNumber !== 'string' || !/^\+?\d{5,20}$/.test(contact.phoneNumber)) throw new Error('对方暂未提供可用联系电话，请先发消息沟通');
        wx.makePhoneCall({ phoneNumber: contact.phoneNumber, fail: error => {
          if (current() && !/cancel/i.test(error.errMsg || '')) ui.notify(new Error('未能拨打电话，请稍后重试或发消息联系'));
        } });
      } catch (error) { if (current()) ui.notify(error); }
      finally { if (this.generation === generation) this.setData({ busy: false }); }
    },
  },
});
