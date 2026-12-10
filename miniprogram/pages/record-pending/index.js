const store = require('../../utils/store'); const ui = require('../../utils/ui');

const STATUS_LABEL = {
  ORIGINAL_UPLOAD: '待确认（原始照片）',
  AI_EXTRACTED_PENDING: '待确认（识别结果）',
  PROVIDER_NOTE_PENDING: '待确认（陪诊师整理）',
};
const TYPES = [
  { id: 'outpatient', label: '门诊检查报告' },
  { id: 'lab', label: '检验报告' },
  { id: 'imaging', label: '影像检查报告' },
  { id: 'discharge', label: '出院小结' },
  { id: 'prescription', label: '处方与用药记录' },
  { id: 'other', label: '其他就诊资料' },
];

Page({
  data: { records: [], loading: true, error: '', busy: false, today: '' },
  onShow() {
    this.setData({ today: new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10) });
    this.refresh();
  },
  refresh() {
    ui.load(this, 'records', async () => {
      const rows = await store.listPendingRecords('self');
      return rows.map(row => ({
        ...row,
        statusLabel: STATUS_LABEL[row.verificationStatus] || '待确认',
        imageCount: (row.images || []).length,
        needDate: row.visitDateProvided === false,
      }));
    });
  },
  editTitle(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record) return;
    wx.showModal({
      title: '资料名称',
      editable: true,
      placeholderText: record.title,
      content: record.title,
      success: async result => {
        if (!result.confirm) return;
        const title = String(result.content || '').trim();
        if (!title) return ui.notify(new Error('资料名称不能为空'));
        await this.save(record.id, { title });
      },
    });
  },
  pickType(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record) return;
    wx.showActionSheet({
      itemList: TYPES.map(item => item.label),
      success: picked => this.save(record.id, { recordType: TYPES[picked.tapIndex].id }),
    });
  },
  pickDate(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record) return;
    wx.showModal({
      title: '就诊日期',
      editable: true,
      content: record.recordDate,
      placeholderText: '格式 YYYY-MM-DD',
      success: async result => {
        if (!result.confirm) return;
        const visitDate = String(result.content || '').trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(visitDate)) return ui.notify(new Error('日期格式应为 YYYY-MM-DD'));
        await this.save(record.id, { visitDate });
      },
    });
  },
  async save(recordId, patch) {
    if (this.data.busy) return;
    this.setData({ busy: true });
    try { await store.updateRecordMetadata(recordId, patch); wx.showToast({ title: '已保存' }); this.refresh(); }
    catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
  confirm(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record || this.data.busy) return;
    if (record.needDate) return ui.notify(new Error('请先补充就诊日期，不能用上传时间代替'));
    wx.showModal({
      title: '确认归档',
      content: '确认后这份资料会进入正式健康档案，可用于后续查看。',
      success: async result => {
        if (!result.confirm) return;
        this.setData({ busy: true });
        try { await store.confirmRecord(record.id); wx.showToast({ title: '已归档' }); this.refresh(); }
        catch (error) { ui.notify(error); }
        finally { this.setData({ busy: false }); }
      },
    });
  },
  split(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record || this.data.busy) return;
    if ((record.images || []).length < 2) return ui.notify(new Error('至少要有两张照片才能拆分'));
    const images = record.images;
    wx.showActionSheet({
      itemList: images.map(item => '第 ' + (item.pageOrder + 1) + ' 张拆成新资料'),
      success: async picked => {
        const image = images[picked.tapIndex];
        this.setData({ busy: true });
        try { await store.splitRecordImages(record.id, [image.id]); wx.showToast({ title: '已拆分' }); this.refresh(); }
        catch (error) { ui.notify(error); }
        finally { this.setData({ busy: false }); }
      },
    });
  },
  merge(e) {
    const record = this.data.records.find(item => item.id === e.currentTarget.dataset.id);
    if (!record || this.data.busy) return;
    const targets = this.data.records.filter(item => item.id !== record.id);
    if (!targets.length) return ui.notify(new Error('没有可合并的其他待确认资料'));
    wx.showActionSheet({
      itemList: targets.map(item => '合并到「' + item.title + '」'),
      success: async picked => {
        const target = targets[picked.tapIndex];
        const imageIds = (record.images || []).map(item => item.id);
        this.setData({ busy: true });
        try {
          await store.mergeRecordImages(target.id, imageIds);
          wx.showToast({ title: '已合并' });
          this.refresh();
        } catch (error) { ui.notify(error); }
        finally { this.setData({ busy: false }); }
      },
    });
  },
  addMore() { wx.navigateTo({ url: '/pages/records/index' }); },
});
