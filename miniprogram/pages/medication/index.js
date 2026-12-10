const store = require('../../utils/store'); const ui = require('../../utils/ui');

const STATUS_LABEL = { PENDING_CONFIRM: '待确认', CONFIRMED_TAKEN: '已确认服药', NO_RECORD: '无记录' };

Page({
  data: {
    patientId: '', tasks: [], plans: [], loading: true, error: '', busy: false,
    adding: false, drugName: '', dose: '', unit: '片', times: ['08:00'], timing: '餐后', today: '',
  },
  onShow() {
    this.setData({ today: new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10) });
    this.refresh();
  },
  async refresh() {
    this.setData({ loading: true, error: '' });
    try {
      const profile = (await store.listPatients()).find(item => item.isSelf) || (await store.listPatients())[0];
      if (!profile) throw new Error('还没有就诊人档案');
      const [tasks, plans] = await Promise.all([
        store.listMedicationTasks(profile.id, this.data.today),
        store.listMedicationPlans(profile.id),
      ]);
      this.setData({
        patientId: profile.id,
        loading: false,
        tasks: tasks.map(task => ({ ...task, statusLabel: STATUS_LABEL[task.status] || task.status })),
        plans,
      });
    } catch (error) { this.setData({ error: error.message, loading: false }); }
  },
  async confirm(e) {
    const { id } = e.currentTarget.dataset;
    if (this.data.busy) return;
    this.setData({ busy: true });
    try { await store.confirmMedicationTaken(id); wx.showToast({ title: '已确认服药' }); this.refresh(); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  toggleAdd() { this.setData({ adding: !this.data.adding }); },
  name(e) { this.setData({ drugName: e.detail.value }); },
  dose(e) { this.setData({ dose: e.detail.value }); },
  unit(e) { this.setData({ unit: e.detail.value }); },
  timing(e) { const options = ['餐前', '餐后', '随餐', '睡前']; this.setData({ timing: options[e.detail.value] }); },
  pickTime(e) {
    const index = Number(e.currentTarget.dataset.index);
    const times = [...this.data.times];
    times[index] = e.detail.value;
    this.setData({ times });
  },
  addTime() { if (this.data.times.length >= 4) return; this.setData({ times: [...this.data.times, '20:00'] }); },
  async savePlan() {
    const { drugName, dose, unit, times, timing, patientId } = this.data;
    if (this.data.busy) return;
    if (!drugName.trim()) return ui.notify(new Error('请填写药品名称'));
    this.setData({ busy: true });
    try {
      await store.createMedicationPlan(patientId, {
        items: [{ drugName: drugName.trim(), dose: dose.trim(), unit: unit.trim(), times, timing }],
      });
      wx.showToast({ title: '已保存用药计划' });
      this.setData({ adding: false, drugName: '', dose: '' });
      this.refresh();
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  reports() { ui.open('/pages/reports/index'); },
});
