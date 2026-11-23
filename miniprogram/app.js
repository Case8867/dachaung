function normalizeRole(role) { return role === 'guide' ? 'guide' : 'user'; }

App({
  globalData: { role: 'user' },
  onLaunch() {
    const demo = require('./config').mode === 'demo';
    const key = demo ? 'demoRole' : 'sessionRole';
    const token = wx.getStorageSync('sessionToken');
    const signedIn = typeof token === 'string' && !!token && (demo ? token.startsWith('demo-auth-') : !token.startsWith('demo-auth-'));
    const role = signedIn ? normalizeRole(wx.getStorageSync('sessionRole')) : 'user';
    this.globalData.role = role;
    if (wx.getStorageSync(key) !== role) wx.setStorageSync(key, role);
  },
});
