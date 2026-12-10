const ui = require('../utils/ui');
Component({
  data: { selected: 0, tabs: [
    { label: '首页', path: '/pages/home/index', icon: 'house' },
    { label: '订单', path: '/pages/orders/index', icon: 'clipboard-list' },
    { label: '我的', path: '/pages/me/index', icon: 'user-round' },
  ] },
  methods: {
    switchTab(e) {
      const index = Number(e.currentTarget.dataset.index);
      if (index === this.data.selected) return;
      const path = this.data.tabs[index].path;
      if (path === '/pages/orders/index' && !ui.loggedIn()) {
        ui.requireLogin(path, () => wx.switchTab({ url: path }));
        return;
      }
      wx.switchTab({ url: path });
    },
  },
});
