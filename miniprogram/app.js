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
    // api 模式且无有效登录态时静默登录（调试阶段用 device 标识模拟 openid）
    if (!demo && !signedIn) {
      require('./utils/account').silentLogin().then(ok => {
        if (ok) this.globalData.role = normalizeRole(wx.getStorageSync('sessionRole'));
      });
    }
  },
});
