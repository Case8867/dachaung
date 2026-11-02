const store = require('./store');
function role() { return getApp().globalData.role; }
function open(url) {
  const path = url.split('?')[0];
  if (['/pages/home/index', '/pages/orders/index', '/pages/messages/index', '/pages/me/index'].includes(path)) wx.switchTab({ url: path });
  else wx.navigateTo({ url });
}
function notify(error) { wx.showToast({ title: error.message || '操作失败', icon: 'none' }); }
function load(page, key, fn) {
  page.setData({ loading: true, error: '' });
  fn().then(data => page.setData({ [key]: data, loading: false })).catch(error => page.setData({ error: error.message, loading: false }));
}
module.exports = { role, open, notify, load, demo: store.mode === 'demo' };
