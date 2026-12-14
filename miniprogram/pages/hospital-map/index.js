const store = require('../../utils/store');
const ui = require('../../utils/ui');
const location = require('../../utils/location');
const mapUtil = require('../../utils/map');

Page({
  data: {
    latitude: 0, longitude: 0, scale: 14, mapReady: false,
    markers: [], mapItems: [], hospitals: [], selectedId: '',
    loading: false, error: '', denied: false, hint: '',
    keyword: '', cityLabel: '', demo: ui.demo, truncated: false,
  },

  onLoad() {
    const area = location.get() || {};
    this.origin = Number.isFinite(area.latitude) && Number.isFinite(area.longitude)
      ? { latitude: area.latitude, longitude: area.longitude }
      : null;
    this.setData({
      cityLabel: area.label || area.city || '当前服务城市',
      ...(this.origin ? { latitude: this.origin.latitude, longitude: this.origin.longitude, mapReady: true } : {}),
    });
    this.loader = mapUtil.createMapLoader(params => store.mapHospitals({
      ...params,
      ...(this.origin ? { latitude: this.origin.latitude, longitude: this.origin.longitude } : {}),
    }), { delay: 400 });
    this.ready = false;
  },

  onReady() {
    this.mapCtx = wx.createMapContext('hospitalMap', this);
    this.ready = true;
    if (this.data.mapReady) this.loadAroundCenter();
    else this.locate(true);
  },

  onUnload() {
    if (this.loader) this.loader.cancel();
  },

  regionChange(event) {
    if (!this.ready || !this.data.mapReady) return;
    const type = event.type || (event.detail && event.detail.type);
    if (type !== 'end') return;
    this.mapCtx.getRegion({ success: region => this.fetchRegion(region), fail: () => {} });
  },

  loadAroundCenter() {
    if (!this.data.mapReady) return;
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
      this.setData({ loading: false, error: result.error.message || '附近院区加载失败' });
      return;
    }
    const items = result.items || [];
    this.setData({
      hospitals: items,
      mapItems: items,
      selectedId: this.data.selectedId,
      markers: items.map((item, index) => ({
        id: index, latitude: item.latitude, longitude: item.longitude,
        width: 28, height: 34,
        callout: {
          content: item.name + (item.branchName ? '（' + item.branchName + '）' : ''),
          display: 'BYCLICK', padding: 6, borderRadius: 6,
        },
      })),
      truncated: !!result.truncated, hint: result.hint || '',
      loading: false, error: '',
    });
  },

  markerTap(event) {
    const index = Number(event.detail.markerId);
    const item = this.data.mapItems[index];
    if (item) this.select(item.branchId);
  },

  selectItem(event) {
    this.select(event.currentTarget.dataset.branchId);
  },

  select(branchId) {
    const item = this.data.hospitals.find(row => row.branchId === branchId);
    if (!item) return;
    this.setData({ selectedId: branchId });
    if (Number.isFinite(item.latitude) && Number.isFinite(item.longitude)) {
      this.setData({ latitude: item.latitude, longitude: item.longitude, scale: 16, mapReady: true });
    }
  },

  async locate(quiet) {
    try {
      const area = await location.locate();
      this.origin = { latitude: area.latitude, longitude: area.longitude };
      this.setData({
        latitude: area.latitude, longitude: area.longitude, mapReady: true,
        denied: false, error: '', cityLabel: area.label || area.city || '',
        hint: '',
      });
      this.loadAroundCenter();
    } catch (error) {
      this.setData({
        denied: true,
        error: '',
        hint: '未获取定位，地图暂不显示。仍可搜索医院和院区；允许定位后可查看附近位置。',
      });
      if (!quiet) wx.showToast({ title: error.message || '定位失败', icon: 'none' });
    }
  },

  async search() {
    const keyword = String(this.data.keyword || '').trim();
    if (!keyword) return this.loadAroundCenter();
    const area = location.get() || {};
    this.setData({ loading: true, error: '' });
    try {
      const results = await store.listHospitalBranches({
        city: area.city || '',
        q: keyword,
        latitude: this.origin ? this.origin.latitude : undefined,
        longitude: this.origin ? this.origin.longitude : undefined,
        limit: 100,
      });
      const items = Array.isArray(results) ? results : [];
      const withCoordinates = items.filter(item => Number.isFinite(item.latitude) && Number.isFinite(item.longitude) && item.hasVerifiedCoordinates);
      this.setData({
        hospitals: items,
        mapItems: withCoordinates,
        markers: withCoordinates.map((item, index) => ({
          id: index, latitude: item.latitude, longitude: item.longitude,
          width: 28, height: 34,
          callout: { content: item.hospitalName + '（' + item.branchName + '）', display: 'BYCLICK', padding: 6, borderRadius: 6 },
        })),
        selectedId: items[0] ? items[0].branchId : '',
        loading: false,
        hint: withCoordinates.length ? '搜索结果均以具体院区展示' : '找到匹配院区，但暂无已核验地图坐标；仍可从下方列表选择。',
      });
      const first = withCoordinates[0];
      if (first) {
        this.setData({ latitude: first.latitude, longitude: first.longitude, scale: 15, mapReady: true });
      }
      if (!items.length) this.setData({ hint: '没有找到匹配的医院或院区，请更换关键词。' });
    } catch (error) {
      this.setData({ loading: false, error: error.message || '搜索失败' });
    }
  },

  keyword(event) {
    this.setData({ keyword: event.detail.value });
  },

  choose() {
    const item = this.data.hospitals.find(row => row.branchId === this.data.selectedId);
    if (!item) return ui.notify(new Error('请先选择具体医院院区'));
    wx.setStorageSync('mapSelectedHospital', {
      id: item.hospitalId,
      hospitalId: item.hospitalId,
      hospitalName: item.hospitalName || item.name,
      name: item.hospitalName || item.name,
      branchId: item.branchId,
      branchName: item.branchName,
      city: item.city,
      address: item.address,
      latitude: item.latitude,
      longitude: item.longitude,
      coordinateSystem: item.coordinateSystem || '',
    });
    wx.navigateBack({ fail: () => ui.open('/pages/form/index') });
  },
});
