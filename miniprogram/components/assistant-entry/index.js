const ui = require('../../utils/ui');
const WIDTH = 72;
const HEIGHT = 84;
Component({
  properties: { bottomInset: { type: Number, value: 0 } },
  data: { x: 0, y: 0, ready: false, dragging: false },
  lifetimes: { attached() { this.restore(); } },
  pageLifetimes: { show() { this.restore(); }, resize() { this.restore(); } },
  methods: {
    restore() {
      const info = wx.getWindowInfo();
      this.width = info.windowWidth; this.height = info.windowHeight;
      const saved = wx.getStorageSync('assistantPosition') || {};
      const maxY = Math.max(24, this.height - HEIGHT - (this.properties.bottomInset || 0) - 24);
      const ratio = Number.isFinite(saved.ratio) ? Math.max(0, Math.min(1, saved.ratio)) : .62;
      this.setData({ x: saved.side === 'left' ? 8 : this.width - WIDTH - 8, y: Math.max(24, Math.min(maxY, ratio * maxY)), ready: true });
      this.avoidControls();
    },
    start(e) {
      const touch = e.touches[0]; if (!touch) return;
      this.origin = { x: touch.clientX, y: touch.clientY, left: this.data.x, top: this.data.y };
      this.dragDistanceExceeded = false;
    },
    move(e) {
      const touch = e.touches[0]; if (!touch || !this.origin) return;
      const dx = touch.clientX - this.origin.x, dy = touch.clientY - this.origin.y;
      if (Math.abs(dx) + Math.abs(dy) < 8 && !this.dragDistanceExceeded) return;
      this.dragDistanceExceeded = true;
      const maxY = Math.max(24, this.height - HEIGHT - (this.properties.bottomInset || 0) - 24);
      this.setData({ dragging: true, x: Math.max(8, Math.min(this.width - WIDTH - 8, this.origin.left + dx)), y: Math.max(24, Math.min(maxY, this.origin.top + dy)) });
    },
    end() {
      if (!this.origin) return;
      const left = this.data.x + WIDTH / 2 < this.width / 2;
      this.setData({ dragging: false, x: left ? 8 : this.width - WIDTH - 8 });
      const maxY = Math.max(24, this.height - HEIGHT - (this.properties.bottomInset || 0) - 24);
      wx.setStorageSync('assistantPosition', { side: left ? 'left' : 'right', ratio: this.data.y / maxY });
      this.origin = null;
      if (this.dragDistanceExceeded) this.avoidControls();
    },
    avoidControls() {
      if (typeof wx.createSelectorQuery !== 'function') return;
      const inset = this.properties.bottomInset || 0;
      const maxY = Math.max(24, this.height - HEIGHT - inset - 24);
      wx.createSelectorQuery().selectAll('.btn,.small-button,.link,.field,.service-entry,.me-shortcut,.tag,.visit-hospital,.visit-date,.filter-tab,.menu-row,.question-entry,.book-button,.assistant-band-head,.home-family,.city-button').boundingClientRect(rects => {
        if (this.data.dragging || !Array.isArray(rects)) return;
        const obstacles = rects.filter(rect => rect.right > this.data.x && rect.left < this.data.x + WIDTH && rect.bottom > 0 && rect.top < this.height);
        const candidates = [this.data.y, 24, maxY];
        obstacles.forEach(rect => candidates.push(rect.top - HEIGHT - 8, rect.bottom + 8));
        const valid = candidates.filter(y => y >= 24 && y <= maxY && !obstacles.some(rect => y < rect.bottom + 4 && y + HEIGHT > rect.top - 4));
        if (!valid.length) return;
        const y = valid.sort((a, b) => Math.abs(a - this.data.y) - Math.abs(b - this.data.y))[0];
        this.setData({ y });
        wx.setStorageSync('assistantPosition', { side: this.data.x < this.width / 2 ? 'left' : 'right', ratio: y / maxY });
      }).exec();
    },
    handleTap() { if (this.dragDistanceExceeded !== true) ui.open('/pages/messages/index'); },
  },
});
