const store = require('../../utils/store'); const ui = require('../../utils/ui');
Page({
  data: { reminders: [], loading: true, error: '', demo: ui.demo, editing: false, date: '', time: '08:00', title: '', content: '', busy: false },
  onShow() { this.refresh(); }, refresh() { ui.load(this, 'reminders', store.listReminders); },
  edit() { this.setData({ editing: true }); }, close() { this.setData({ editing: false }); },
  input(e) { this.setData({ [e.currentTarget.dataset.field]: e.detail.value }); },
  date(e) { this.setData({ date: e.detail.value }); }, time(e) { this.setData({ time: e.detail.value }); },
  async save() { const { title, content, date, time } = this.data; if (!title.trim() || !date) return ui.notify(new Error('请填写名称和时间')); this.setData({ busy: true }); try { await store.createReminder({ title: title.trim(), content: content.trim(), remindAt: date + ' ' + time }); this.setData({ editing: false, title: '', content: '', date: '' }); this.refresh(); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
  async toggle(e) { try { await store.toggleReminder(e.currentTarget.dataset.id); this.refresh(); } catch (error) { ui.notify(error); } },
});
