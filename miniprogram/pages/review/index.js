const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { rating: 5, content: '', busy: false, demo: ui.demo }, onLoad(options) { this.id = options.id; },
  rate(e) { this.setData({ rating: Number(e.currentTarget.dataset.rating) }); }, input(e) { this.setData({ content: e.detail.value }); },
  async submit() { if (this.data.busy) return; this.setData({ busy: true }); try { await store.review(this.id, { rating: this.data.rating, content: this.data.content.trim() }); wx.showToast({ title: ui.demo ? '演示评价已保存' : '评价成功' }); wx.navigateBack(); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
});
