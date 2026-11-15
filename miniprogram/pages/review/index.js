const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { rating: 5, contentId: '', content: '', busy: false, demo: ui.demo, comments: ['服务耐心细致，沟通很清楚', '准时到达，熟悉就诊流程', '服务安排基本满意', '沟通和时间安排有待改进'].map((label, i) => ({ id: String(i), label })) },
  onLoad(options) { this.id = options.id; }, rate(e) { this.setData({ rating: Number(e.currentTarget.dataset.rating) }); },
  comment(e) { this.setData({ contentId: e.detail.value, content: e.detail.item.label }); },
  async submit() { if (this.data.busy) return; this.setData({ busy: true }); try { await store.review(this.id, { rating: this.data.rating, content: this.data.content }); wx.showToast({ title: ui.demo ? '演示评价已保存' : '评价成功' }); wx.navigateBack(); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
});
