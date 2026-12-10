const config = require('../config');
function role() { return getApp().globalData.role; }

// 需要登录后才能查看的页面；未登录点击时弹登录引导，登录后回到原页
const PROTECTED = [
  '/pages/orders/index', '/pages/form/index', '/pages/detail/index', '/pages/pay/index',
  '/pages/records/index', '/pages/record-detail/index', '/pages/record-pending/index',
  '/pages/hospital-map/index',
  '/pages/medication/index', '/pages/reports/index', '/pages/reminders/index',
  '/pages/family/index', '/pages/review/index', '/pages/service/index',
  '/pages/chat/index', '/pages/square/index', '/pages/guide-profile/index',
  '/pages/income/index', '/pages/guide-reviews/index',
];
function loggedIn() {
  if (config.mode === 'demo') return true;
  const token = wx.getStorageSync('sessionToken');
  return typeof token === 'string' && !!token && !token.startsWith('demo-auth-');
}
function requireLogin(url, onOk) {
  if (loggedIn()) { if (onOk) onOk(); return true; }
  wx.showModal({
    title: '登录后查看',
    content: '该功能需要登录后使用，是否现在登录？',
    confirmText: '去登录',
    cancelText: '暂不',
    success(res) {
      if (res.confirm) wx.navigateTo({ url: '/pages/login/index?next=' + encodeURIComponent(url) });
    },
  });
  return false;
}
function open(url) {
  const path = url.split('?')[0];
  if (PROTECTED.indexOf(path) !== -1 && !requireLogin(url)) return;
  if (['/pages/home/index', '/pages/orders/index', '/pages/me/index'].includes(path)) wx.switchTab({ url: path });
  else wx.navigateTo({ url });
}
function notify(error) { wx.showToast({ title: error.message || '操作失败', icon: 'none' }); }
function load(page, key, fn) {
  const session = () => require('../config').mode === 'demo' ? role() : wx.getStorageSync('sessionToken');
  const token = session(), generation = (page.loadGeneration || 0) + 1;
  page.loadGeneration = generation;
  const current = () => page.loadGeneration === generation && token === session();
  page.setData({ loading: true, error: '' });
  fn().then(data => { if (current()) page.setData({ [key]: data, loading: false }); }).catch(error => { if (current()) page.setData({ error: error.message, loading: false }); });
}
function syncTab(page, selected) {
  const bar = typeof page.getTabBar === 'function' && page.getTabBar();
  if (bar) bar.setData({ selected });
}
module.exports = {
  role, open, notify, load, syncTab, requireLogin, loggedIn,
  // 动态读取，避免模块加载后切换 config.mode 时取值陈旧
  get demo() { return config.mode === 'demo'; },
};
