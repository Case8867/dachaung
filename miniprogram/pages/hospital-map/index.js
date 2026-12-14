const store = require('../../utils/store'); const ui = require('../../utils/ui');
const location = require('../../utils/location'); const mapUtil = require('../../utils/map');

const DEFAULT_CENTER = { latitude: 39.9042, longitude: 116.4074 };

Page({
  data: {
    latitude: DEFAULT_CENTER.latitude, longitude: DEFAULT_CENTER.longitude, scale: 14,
    markers: [], hospitals: [], selectedId: '', loading: true, error: '', denied: false,
    hint: '', keyword: '', cityLabel: '', demo: ui.demo, truncated: false,
  },
  onLoad() {
    const area = location.get() || {};
    const center = area.latitude && area.longitude ? { latitude: area.latitude, longitude: area.longitude } : DEFAULT_CENTER;
    this.setData({ latitude: center.latitude, longitude: center.longitude, cityLabel: area.label || area.city || '' });
    this.loader = mapUtil.createMapLoader(params => store.mapHospitals({
      ...params,
      ...(this.origin ? { latitude: this.origin.latitude, longitude: this.origin.longitude } : {}),
    }), { delay: 400 });
    this.ready = false;
  },
  onReady() { this.mapCtx = wx.createMapContext('hospitalMap', this); this.ready = true; this.loadAroundCenter(); },
  onUnload() { if (this.loader) this.loader.cancel(); },
  regionChange(event) {
    if (!this.ready) return;
    const type = event.type || (event.detail && event.detail.type);
    if (type !== 'end') return;
    this.mapCtx.getRegion({
      success: region => this.fetchRegion(region),
      fail: () => {},
    });
  },
  loadAroundCenter() {
    const lat = this.data.latitude, lng = this.data.longitude, delta = 0.05;
    this.fetchRegion({
      southwest: { latitude: lat - delta, longitude: lng - delta },
      northeast: { latitude: lat + delta, longitude: lng + delta },
    });
  },
  async fetchRegion(region) {
    const bbox = mapUtil.bboxFromRegion(region);
    if (!bbox) return;
    const result = await this.loader.schedule(region, this.data.scale);
    if (!result) return;
    if (result.error) {
      // 请求失败不清空已有有效数据
      this.setData({ loading: false, error: result.error.message || '附近医院加载失败' });
      return;
    }
    const items = result.items || [];
    this.setData({
      hospitals: items,
      selectedId: items.some(item => item.hospitalId === this.data.selectedId) ? this.data.selectedId : '',
      markers: items.map((item, index) => ({
        id: index, latitude: item.latitude, longitude: item.longitude, width: 28, height: 34,
        callout: { content: item.name, display: 'BYCLICK', padding: 6, borderRadius: 6 },
      })),
      truncated: !!result.truncated, hint: result.hint || '',
      loading: false, error: '', denied: false,
    });
  },
  markerTap(event) {
    const index = Number(event.detail.markerId);
    const item = this.data.hospitals[index];
    if (item) this.select(item.hospitalId);
  },
  selectItem(event) { this.select(event.currentTarget.dataset.id); },
  select(hospitalId) {
    const item = this.data.hospitals.find(row => row.hospitalId === hospitalId);
    if (!item) return;
    this.setData({ selectedId: hospitalId, latitude: item.latitude, longitude: item.longitude, scale: 16 });
  },
  async locate() {
    try {
      const area = await location.locate();
      this.setData({ latitude: area.latitude, longitude: area.longitude, denied: false, cityLabel: area.label || '' });
      this.loadAroundCenter();
    } catch (error) {
      this.setData({ denied: true, error: error.message });
    }
  },
  search() {
    const keyword = String(this.data.keyword || '').trim();
    if (!keyword) return this.loadAroundCenter();
    store.searchDirectory(keyword).then(results => {
      const hospital = (results || []).find(item => item.type === 'hospital');
      if (!hospital) return ui.notify(new Error('未找到匹配医院，可切换城市或拖动地图查看'));
      this.setData({ latitude: hospital.latitude || this.data.latitude, longitude: hospital.longitude || this.data.longitude, scale: 15 });
      this.loadAroundCenter();
    }).catch(error => ui.notify(error));
  },
  keyword(event) { this.setData({ keyword: event.detail.value }); },
  choose() {
    const item = this.data.hospitals.find(row => row.hospitalId === this.data.selectedId);
    if (!item) return ui.notify(new Error('请先在地图或列表中选择医院'));
    wx.setStorageSync('mapSelectedHospital', {
      id: item.hospitalId, name: item.name, city: item.city, address: item.address,
      departments: item.departments || [],
    });
    wx.navigateBack({ fail: () => ui.open('/pages/form/index') });
  },
  toDetail() {
    const id = this.data.selectedId;
    if (id) ui.open('/pages/directory/index?hospitalId=' + encodeURIComponent(id));
  },
});
