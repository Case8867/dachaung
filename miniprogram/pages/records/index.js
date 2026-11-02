const store = require('../../utils/store'); const ui = require('../../utils/ui'); const api = require('../../utils/api');
Page({
  data: { records: [], loading: true, error: '', demo: ui.demo, busy: false },
  onShow() { this.refresh(); },
  refresh() { ui.load(this, 'records', store.listRecords); },
  upload() {
    if (ui.demo) return wx.showModal({ title: '演示模式', content: '为保护真实病历，连接后端并完成授权后才可上传照片。', showCancel: false });
    if (ui.role() === 'family') return ui.notify(new Error('请先完成长者资料上传授权'));
    if (!wx.getStorageSync('sessionToken')) return ui.notify(new Error('请先登录后上传'));
    wx.showModal({ title: '上传病历', content: '请输入资料标题，确认后选择图片', editable: true, placeholderText: '如门诊检查报告', success: modal => {
      if (!modal.confirm) return;
      const title = (modal.content || '').trim();
      if (!title || title.length > 60) return ui.notify(new Error('请输入不超过 60 字的资料标题'));
      wx.chooseMedia({ count: 1, mediaType: ['image'], sourceType: ['album', 'camera'], success: res => {
      const file = res.tempFiles[0]; if (!file || file.size > 10 * 1024 * 1024) return ui.notify(new Error('图片不能超过 10 MB'));
      this.setData({ busy: true });
      wx.uploadFile({ url: require('../../config').baseUrl + '/records/upload', filePath: file.tempFilePath, name: 'file', formData: { title }, header: { Authorization: 'Bearer ' + wx.getStorageSync('sessionToken') },
        success: result => { try { const body = JSON.parse(result.data); if (result.statusCode < 200 || result.statusCode >= 300 || body.code !== 0) throw new Error(body.message || '上传失败'); wx.showToast({ title: '上传成功' }); this.refresh(); } catch (error) { ui.notify(error); } },
        fail: () => ui.notify(new Error('上传失败，请重试')), complete: () => this.setData({ busy: false }),
      });
      } });
    } });
  },
  preview(e) { ui.open('/pages/record-detail/index?id=' + e.currentTarget.dataset.id); },
});
