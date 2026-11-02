App({
  globalData: { role: 'elder' },
  onLaunch() {
    const role = wx.getStorageSync(require('./config').mode === 'demo' ? 'demoRole' : 'sessionRole');
    if (['elder', 'family', 'guide'].includes(role)) this.globalData.role = role;
  },
  setRole(role) {
    if (require('./config').mode !== 'demo') return;
    this.globalData.role = role;
    wx.setStorageSync('demoRole', role);
    wx.switchTab({ url: '/pages/home/index' });
  },
});
