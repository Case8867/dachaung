const store = require('../../utils/store'); const ui = require('../../utils/ui');
const presentation = require('../../utils/presentation');
const templates = [{ id: 'prepare', label: '复诊前准备', content: '带好身份证、医保卡、就诊卡与既往检查报告' }, { id: 'visit', label: '按时到院就诊', content: '提前出发，与陪诊师确认见面时间及地点' }, { id: 'medicine', label: '按医嘱用药', content: '按医生已确认的医嘱用药；有疑问先咨询医生' }, { id: 'check', label: '复查提醒', content: '按医生已确认的计划安排复查' }];
Page({
  data: { reminders: { items: [], pendingCount: 0, doneCount: 0 }, loading: true, error: '', demo: ui.demo, editing: false, date: '', time: '08:00', templateId: '', title: '', content: '', busy: false, templates, contents: [], contentId: '' },
  onShow() { this.refresh(); }, refresh() { ui.load(this, 'reminders', async () => { const items = (await store.listReminders()).map(item => ({ ...item, ...presentation.appointment(item.remindAt) })); return { items, pendingCount: items.filter(item => !item.done).length, doneCount: items.filter(item => item.done).length }; }); },
  edit() { this.setData({ editing: true }); }, close() { this.setData({ editing: false }); },
  template(e) { const item = e.detail.item; const contents = [{ id: 'default', label: item.content }, { id: 'family', label: item.content + '；提醒家属一起准备' }]; this.setData({ templateId: item.id, title: item.label, contents, contentId: 'default', content: item.content }); },
  content(e) { this.setData({ contentId: e.detail.value, content: e.detail.item.label }); },
  date(e) { this.setData({ date: e.detail.value }); }, time(e) { this.setData({ time: e.detail.value }); },
  async save() { const { title, content, date, time } = this.data; if (this.data.busy) return; if (!title || !date) return ui.notify(new Error('请选择提醒事项和日期')); this.setData({ busy: true }); try { await store.createReminder({ title, content, remindAt: date + ' ' + time }); this.setData({ editing: false, title: '', content: '', date: '', templateId: '', contentId: '' }); this.refresh(); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
  async toggle(e) { try { await store.toggleReminder(e.currentTarget.dataset.id); this.refresh(); } catch (error) { ui.notify(error); } },
});
