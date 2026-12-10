const store = require('../../utils/store'); const ui = require('../../utils/ui');

function today() { return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10); }
const TYPES = [
  { id: 'outpatient', label: '门诊检查报告' },
  { id: 'lab', label: '检验报告' },
  { id: 'imaging', label: '影像检查报告' },
  { id: 'discharge', label: '出院小结' },
  { id: 'prescription', label: '处方与用药记录' },
  { id: 'other', label: '其他就诊资料' },
];

Page({
  data: {
    records: [], pendingCount: 0, loading: true, error: '', demo: ui.demo, busy: false,
    visitDate: '', maxDate: '', types: TYPES,
    patients: [], patientId: 'self', patientLabel: '本人',
  },
  onShow() {
    const date = today();
    this.setData({ maxDate: date, visitDate: this.data.visitDate || date });
    this.initPatients();
  },
  async initPatients() {
    try {
      const list = await store.listPatients();
      const self = list.find(item => item.isSelf) || list[0];
      const current = list.find(item => item.id === this.data.patientId) || self;
      this.setData({
        patients: list,
        patientId: current ? current.id : 'self',
        patientLabel: current ? current.name : '本人',
      });
    } catch (error) { /* 保持默认本人档案 */ }
    this.refresh();
    this.loadPending();
  },
  switchPatient(e) {
    const id = e.currentTarget.dataset.id;
    const item = (this.data.patients || []).find(row => row.id === id);
    if (!item || id === this.data.patientId) return;
    this.setData({ patientId: id, patientLabel: item.name });
    this.refresh();
    this.loadPending();
  },
  refresh() {
    const patientId = this.data.patientId;
    ui.load(this, 'records', () => store.patientRecords(patientId));
    this.loadPending();
  },
  async loadPending() {
    try {
      const pending = await store.listPendingRecords(this.data.patientId || 'self');
      this.setData({ pendingCount: pending.length });
    } catch (error) { this.setData({ pendingCount: 0 }); }
  },
  pickDate(e) { this.setData({ visitDate: e.detail.value }); },
  upload() {
    if (ui.demo) return ui.notify(new Error('病历上传服务暂未配置'));
    if (!wx.getStorageSync('sessionToken')) return ui.notify(new Error('请先登录后上传'));
    const visitDate = this.data.visitDate;
    if (!visitDate) return ui.notify(new Error('请选择资料上的就诊日期'));
    wx.showActionSheet({
      itemList: TYPES.map(item => item.label),
      success: modal => {
        const type = TYPES[modal.tapIndex];
        wx.chooseMedia({
          count: 9,
          mediaType: ['image'],
          sourceType: ['album', 'camera'],
          success: res => this.submitBatch(type, visitDate, res.tempFiles || []),
        });
      },
    });
  },
  async submitBatch(type, visitDate, files) {
    const usable = files.filter(file => file && file.size <= 10 * 1024 * 1024);
    if (!usable.length) return ui.notify(new Error('图片不能超过 10 MB'));
    if (usable.length !== files.length) ui.notify(new Error('已跳过超过 10 MB 的图片'));
    this.setData({ busy: true });
    try {
      const batch = await store.createUploadBatch({
        uploadSource: 'album',
        patientId: this.data.patientId || 'self',
      });
      const images = [];
      for (const file of usable) {
        images.push(await store.uploadBatchImage(batch.id, file.tempFilePath));
      }
      await store.confirmUploadBatch(batch.id, {
        records: [
          {
            title: type.label,
            recordType: type.id,
            visitDate,
            imageIds: images.map(image => image.id),
          },
        ],
      });
      wx.showToast({ title: '已上传，待确认归档' });
      wx.navigateTo({ url: '/pages/record-pending/index' });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  pending() { ui.open('/pages/record-pending/index'); },
  preview(e) { ui.open('/pages/record-detail/index?id=' + e.currentTarget.dataset.id); },
});
