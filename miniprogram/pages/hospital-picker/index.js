const store = require('../../utils/store');
const location = require('../../utils/location');
const ui = require('../../utils/ui');

Page({
  data: {
    keyword: '',
    cityLabel: '',
    locationText: '定位后可按距离查看附近院区',
    locating: false,
    loading: true,
    error: '',
    hint: '',
    hospitals: [],
    hasLocation: false,
  },

  onLoad() {
    const area = location.get() || {};
    this.origin = null;
    this.setData({
      city: area.city || '',
      cityLabel: area.label || area.city || '当前服务城市',
      hasLocation: Number.isFinite(area.latitude) && Number.isFinite(area.longitude),
    });
    if (this.data.hasLocation) {
      this.origin = { latitude: area.latitude, longitude: area.longitude };
      this.setData({ locationText: '已获取当前位置' });
    }
    this.loadBranches('');
  },

  onShow() {
    const picked = wx.getStorageSync('mapSelectedHospital');
    if (!picked || !picked.branchId) return;
    wx.removeStorageSync('mapSelectedHospital');
    wx.setStorageSync('hospitalPickerSelected', {
      hospitalId: picked.hospitalId || picked.id,
      hospitalName: picked.hospitalName || picked.name,
      branchId: picked.branchId,
      branchName: picked.branchName || '',
      city: picked.city || this.data.city,
      address: picked.address || '',
      latitude: picked.latitude,
      longitude: picked.longitude,
      coordinateSystem: picked.coordinateSystem || '',
    });
    wx.navigateBack();
  },

  onUnload() {
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.requestGeneration = (this.requestGeneration || 0) + 1;
  },

  async loadBranches(keyword) {
    const generation = (this.requestGeneration || 0) + 1;
    this.requestGeneration = generation;
    const area = location.get() || {};
    const params = {
      city: area.city || this.data.city,
      q: String(keyword || '').trim(),
      limit: 100,
    };
    if (this.origin) {
      params.latitude = this.origin.latitude;
      params.longitude = this.origin.longitude;
    }
    this.setData({ loading: true, error: '' });
    try {
      const result = await store.listHospitalBranches(params);
      if (generation !== this.requestGeneration) return;
      this.setData({
        hospitals: Array.isArray(result) ? result : [],
        loading: false,
        hint: this.origin
          ? '距离为直线距离，实际出行距离以导航为准'
          : '开启定位可按距离排序；也可以直接搜索医院名称、院区或地址',
      });
    } catch (error) {
      if (generation !== this.requestGeneration) return;
      this.setData({ loading: false, error: error.message || '医院目录加载失败' });
    }
  },

  inputKeyword(event) {
    const keyword = event.detail.value || '';
    this.setData({ keyword });
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.loadBranches(keyword), 300);
  },

  clearKeyword() {
    this.setData({ keyword: '' });
    this.loadBranches('');
  },

  confirmSearch() {
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.loadBranches(this.data.keyword);
  },

  async locate() {
    if (this.data.locating) return;
    this.setData({ locating: true, error: '' });
    try {
      const area = await location.locate();
      this.origin = { latitude: area.latitude, longitude: area.longitude };
      this.setData({
        city: area.city,
        cityLabel: area.label || area.city,
        locationText: '已定位到当前位置',
        hasLocation: true,
      });
      await this.loadBranches(this.data.keyword);
    } catch (error) {
      this.origin = null;
      this.setData({
        hasLocation: false,
        locationText: '定位未成功，可继续搜索医院',
        hint: '请允许位置权限，或直接输入医院名称、院区或地址。',
        error: '',
      });
      wx.showToast({ title: error.message || '定位失败，可手动搜索', icon: 'none' });
      await this.loadBranches(this.data.keyword);
    } finally {
      this.setData({ locating: false });
    }
  },

  choose(event) {
    const branchId = event.currentTarget.dataset.branchId;
    const item = this.data.hospitals.find(row => row.branchId === branchId);
    if (!item) return;
    wx.setStorageSync('hospitalPickerSelected', {
      hospitalId: item.hospitalId,
      hospitalName: item.hospitalName,
      branchId: item.branchId,
      branchName: item.branchName,
      city: item.city,
      address: item.address,
      latitude: item.latitude,
      longitude: item.longitude,
      coordinateSystem: item.coordinateSystem || '',
    });
    wx.navigateBack({
      fail: () => ui.open('/pages/form/index'),
    });
  },

  openMap() {
    ui.open('/pages/hospital-map/index?from=picker');
  },
});
