const location = require('../../utils/location');
const store = require('../../utils/store');
const ui = require('../../utils/ui');
Page({
  data: { current: {}, busy: false, searching: false, query: '', results: [], error: '', searchError: '', demo: ui.demo, region: ['北京市', '北京市', '东城区'] },
  onLoad() { this.setData({ current: location.get() }); return this.locate(); },
  onShow() { this.setData({ current: location.get() }); },
  onUnload() { this.searchGeneration = (this.searchGeneration || 0) + 1; },
  async locate() { if (this.data.busy) return; this.setData({ busy: true, error: '' }); try { const current = await location.locate(); this.setData({ current }); wx.showToast({ title: '定位已更新' }); } catch (error) { this.setData({ error: error.message }); } finally { this.setData({ busy: false }); } },
  async search(e) {
    const query = e.detail.value.trim(), generation = (this.searchGeneration || 0) + 1; this.searchGeneration = generation;
    this.setData({ query: e.detail.value, results: [], searching: !!query });
    if (!query) return;
    try { const results = await store.searchDirectory(query); if (this.searchGeneration === generation) this.setData({ results, searching: false, searchError: '' }); }
    catch (error) { if (this.searchGeneration === generation) this.setData({ searching: false, searchError: error.message }); }
  },
  clearSearch() { this.searchGeneration = (this.searchGeneration || 0) + 1; this.setData({ query: '', results: [], searching: false, searchError: '' }); },
  chooseResult(e) {
    const result = this.data.results.find(item => item.id === e.currentTarget.dataset.id); if (!result) return;
    const current = result.type === 'hospital'
      ? location.save({ city: result.city, source: 'manual', placeId: result.id, placeName: result.name, label: result.city + ' · ' + result.name })
      : location.save({ city: result.city, source: 'manual', label: result.city + ' · 手动选择' });
    this.searchGeneration = (this.searchGeneration || 0) + 1; this.setData({ current, results: [], query: '' });
    this.done();
  },
  region(e) { this.searchGeneration = (this.searchGeneration || 0) + 1; this.setData({ region: e.detail.value, current: location.chooseRegion(e.detail.value), error: '', results: [], query: '' }); this.done(); },
  settings() { wx.openSetting({ success: () => this.setData({ error: '如已允许定位，请再次点击定位按钮' }) }); },
  done() { wx.navigateBack({ fail: () => wx.switchTab({ url: '/pages/home/index' }) }); },
});
