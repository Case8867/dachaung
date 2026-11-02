const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({ data: { reviews: null, loading: true, error: '', demo: ui.demo }, onShow() { this.refresh(); }, refresh() { ui.load(this, 'reviews', store.getGuideReviews); } });
