function normalizeRole(role) { return role === 'guide' ? 'guide' : 'user'; }

App({
  globalData: { role: 'user' },
  onLaunch() {
    const key = require('./config').mode === 'demo' ? 'demoRole' : 'sessionRole';
    const storedRole = wx.getStorageSync(key);
    const role = normalizeRole(storedRole);
    this.globalData.role = role;
    if (storedRole !== role) wx.setStorageSync(key, role);
  },
  setRole(role) {
    if (require('./config').mode !== 'demo') return;
    this.globalData.role = normalizeRole(role);
    wx.setStorageSync('demoRole', this.globalData.role);
    wx.switchTab({ url: '/pages/home/index' });
  },
});
