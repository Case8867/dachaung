Component({
  data: { selected: 0, tabs: [
    { label: '首页', path: '/pages/home/index', icon: 'house' },
    { label: '订单', path: '/pages/orders/index', icon: 'clipboard-list' },
    { label: '我的', path: '/pages/me/index', icon: 'user-round' },
  ] },
  methods: { switchTab(e) { const index = Number(e.currentTarget.dataset.index); if (index !== this.data.selected) wx.switchTab({ url: this.data.tabs[index].path }); } },
});
