const store = require('../../utils/store'); const ui = require('../../utils/ui');

const LEVEL_LABEL = { NORMAL: '一般关注', HIGH: '需要关注', EMERGENCY: '紧急' };

Page({
  data: { patientId: '', reports: [], risks: [], loading: true, error: '', busy: false },
  onShow() { this.refresh(); },
  async refresh() {
    this.setData({ loading: true, error: '' });
    try {
      const patients = await store.listPatients();
      const profile = patients.find(item => item.isSelf) || patients[0];
      if (!profile) throw new Error('还没有就诊人档案');
      const [reports, risks] = await Promise.all([
        store.listDailyReports(profile.id).catch(() => []),
        store.listRiskEvents(profile.id).catch(() => []),
      ]);
      this.setData({
        patientId: profile.id,
        loading: false,
        reports,
        risks: risks.map(item => ({ ...item, levelLabel: LEVEL_LABEL[item.level] || item.level })),
      });
    } catch (error) { this.setData({ error: error.message, loading: false }); }
  },
  async ack(e) {
    const { id } = e.currentTarget.dataset;
    if (this.data.busy) return;
    this.setData({ busy: true });
    try { await store.ackRiskEvent(this.data.patientId, id); wx.showToast({ title: '已确认收到' }); this.refresh(); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
});
