const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');

function nowText() { return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' '); }

Page({
  data: {
    order: null, loading: true, error: '', demo: ui.demo, busy: false,
    arrived: false, started: false, nextLabel: '', nextHint: '', canRecord: false,
    pickups: [], canPickup: false, pickupText: '（未提交）',
  },
  onLoad(options) { this.id = options.id; },
  onShow() { this.refresh(); },
  refresh() {
    ui.load(this, 'order', async () => {
      const raw = await store.getOrder(this.id); if (!raw) return raw;
      const order = presentation.order(raw);
      const events = order.events || [];
      const types = events.map(event => event.type || '');
      const arrived = types.includes('arrived_hospital') || events.some(event => /到达医院/.test(event.title || ''));
      const started = types.includes('service_started') || events.some(event => /开始陪诊/.test(event.title || ''));
      const submitted = types.includes('completion_submitted');
      const pickups = order.medicationPickupConsent ? await store.listPickups(this.id).catch(() => []) : [];
      return {
        ...order, arrived, started, submitted, pickups,
        nextLabel: !arrived ? '到达医院' : !started ? '开始陪诊' : '完成交接',
        nextHint: !arrived ? '到院后记录（定位失败可手动补录）' : !started ? '开始服务时记录' : '提交后等待用户确认完成',
        canRecord: ['WAIT_SERVICE', 'IN_SERVICE'].includes(order.statusCode) && !submitted,
        canPickup: order.actions && order.actions.canPickup === true && pickups.length === 0,
        pickupText: pickups.length ? '已提交取药记录（不代表患者已收到）' : '（未提交）',
        demo: ui.demo,
      };
    });
  },
  record(e) {
    const title = e.currentTarget.dataset.title;
    if (this.data.busy) return;
    if (title === '到达医院') return this.checkin();
    this.setData({ busy: true });
    store.addServiceEvent(this.id, title)
      .then(() => { wx.showToast({ title: '已记录' }); this.refresh(); })
      .catch(ui.notify)
      .finally(() => this.setData({ busy: false }));
  },
  checkin() {
    if (this.data.busy) return;
    this.setData({ busy: true });
    wx.getLocation({
      type: 'gcj02',
      success: location => {
        store.checkin(this.id, {
          latitude: location.latitude,
          longitude: location.longitude,
          accuracy: location.accuracy,
        })
          .then(() => { wx.showToast({ title: '已记录到达' }); this.refresh(); })
          .catch(ui.notify)
          .finally(() => this.setData({ busy: false }));
      },
      fail: () => this.manualCheckin(),
    });
  },
  manualCheckin() {
    wx.showModal({
      title: '定位失败',
      editable: true,
      placeholderText: '填写无法定位的原因，例如"医院内无信号"',
      confirmText: '补录',
      success: result => {
        if (!result.confirm) return this.setData({ busy: false });
        const reason = String(result.content || '').trim();
        if (!reason) return ui.notify(new Error('请填写定位失败原因'));
        this.setData({ busy: true });
        store.manualCheckin(this.id, { reason })
          .then(() => { wx.showToast({ title: '已人工补录' }); this.refresh(); })
          .catch(ui.notify)
          .finally(() => this.setData({ busy: false }));
      },
    });
  },
  pickup() {
    if (this.data.busy || !this.data.canPickup) return;
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['camera', 'album'],
      success: res => {
        const file = res.tempFiles[0];
        if (!file) return;
        if (file.size > 10 * 1024 * 1024) return ui.notify(new Error('图片不能超过 10 MB'));
        this.setData({ busy: true });
        store.uploadPickup(this.id, file.tempFilePath, nowText())
          .then(() => { wx.showToast({ title: '已提交取药记录' }); this.refresh(); })
          .catch(ui.notify)
          .finally(() => this.setData({ busy: false }));
      },
    });
  },
});
