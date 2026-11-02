const config = require('../config');
const api = require('./api');

const seed = {
  orders: [
    { id: 'demo-1', hospital: '东城人民医院', department: '心内科', visitAt: '2026-11-05 08:30', patientName: '王阿姨', budgetMin: 180, budgetMax: 260, serviceItems: ['陪同挂号', '候诊陪同'], notes: '步行较慢', status: 'accepted', guideName: '周师傅', events: [{ title: '导医已接单', at: '2026-11-02 10:12', by: '周师傅' }] },
    { id: 'demo-2', hospital: '市第二医院', department: '内分泌科', visitAt: '2026-10-21 09:00', patientName: '王阿姨', budgetMin: 160, budgetMax: 220, serviceItems: ['复诊陪同'], notes: '', status: 'completed', guideName: '周师傅', events: [{ title: '服务已完成', at: '2026-10-21 12:00', by: '周师傅' }] },
  ],
  records: [{ id: 'record-1', title: '心电图检查报告', hospital: '东城人民医院', recordDate: '2026-10-21', patientName: '王阿姨', demo: true }],
  reminders: [{ id: 'reminder-1', title: '复诊前准备', remindAt: '2026-11-05 07:00', content: '带医保卡、检查报告和就诊卡', done: false }],
  messages: [{ id: 'message-1', title: '陪诊订单已确认', content: '周师傅将为您提供服务', target: '/pages/detail/index?id=demo-1' }],
  family: [{ id: 'family-1', name: '林女士', relation: '女儿', status: 'confirmed' }, { id: 'family-2', name: '王阿姨', relation: '母亲', status: 'confirmed' }],
};

function localData() {
  const saved = wx.getStorageSync('demoData');
  if (saved && saved.orders) return saved;
  wx.setStorageSync('demoData', seed);
  return seed;
}

function save(data) { wx.setStorageSync('demoData', data); }
function list(key, remote) { return config.mode === 'api' ? remote() : Promise.resolve(localData()[key] || []); }
function now() { return new Date().toISOString().slice(0, 16).replace('T', ' '); }
function id() { return 'demo-' + Date.now() + '-' + Math.floor(Math.random() * 1000); }

async function createOrder(order) {
  const error = api.validateOrder(order);
  if (error) throw new Error(error);
  if (config.mode === 'api') return api.createOrder(order);
  const data = localData();
  const created = { ...order, id: id(), status: 'pending', guideName: '', events: [{ title: '已发布陪诊需求', at: now(), by: '本机演示' }] };
  data.orders.unshift(created); save(data); return created;
}

async function acceptOrder(orderId) {
  if (config.mode === 'api') return api.acceptOrder(orderId);
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (!order || order.status !== 'pending') throw new Error('订单已被接单或不可接单');
  order.status = 'accepted'; order.guideName = '演示导医';
  order.events.push({ title: '导医已接单', at: now(), by: '演示导医' }); save(data); return order;
}

async function cancelOrder(orderId) {
  if (config.mode === 'api') return api.cancelOrder(orderId, '用户取消');
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (!order || !['pending', 'accepted'].includes(order.status)) throw new Error('当前订单不可取消');
  order.status = 'cancelled'; order.events.push({ title: '订单已取消', at: now(), by: '本机演示' }); save(data); return order;
}

async function addServiceEvent(orderId, title) {
  if (config.mode === 'api') return api.addServiceEvent(orderId, { title });
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (!order || !['accepted', 'serving'].includes(order.status)) throw new Error('当前订单不能记录服务');
  const arrived = order.events.some(event => event.title === '到达医院');
  const started = order.events.some(event => event.title === '开始陪诊');
  if (!['到达医院', '开始陪诊', '添加服务节点', '完成交接'].includes(title)) throw new Error('不支持的服务节点');
  if (title === '到达医院' && arrived) throw new Error('已记录到达医院');
  if (title === '开始陪诊' && (!arrived || started)) throw new Error('请先记录到达医院');
  if (['添加服务节点', '完成交接'].includes(title) && !started) throw new Error('请先记录开始陪诊');
  order.status = title === '完成交接' ? 'completed' : 'serving';
  order.events.push({ title, at: now(), by: '演示导医' }); save(data); return order;
}

async function createReminder(reminder) {
  if (config.mode === 'api') return api.createReminder(reminder);
  const data = localData(), created = { ...reminder, id: id(), done: false };
  data.reminders.unshift(created); save(data); return created;
}

async function toggleReminder(reminderId) {
  if (config.mode === 'api') return api.request('/reminders/' + encodeURIComponent(reminderId) + '/complete', 'POST');
  const data = localData(), reminder = data.reminders.find(x => x.id === reminderId);
  if (reminder) { reminder.done = !reminder.done; save(data); }
  return reminder;
}

async function addRecord(record) {
  if (config.mode === 'api') return api.createRecord(record);
  const data = localData(), created = { ...record, id: id(), demo: true };
  data.records.unshift(created); save(data); return created;
}

async function review(orderId, body) {
  if (config.mode === 'api') return api.submitReview(orderId, body);
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (!order || order.status !== 'completed' || order.review) throw new Error('当前订单不能评价');
  order.review = body; save(data); return order;
}

module.exports = {
  mode: config.mode, listOrders: () => list('orders', api.listOrders),
  listAvailableOrders: () => config.mode === 'api' ? api.listAvailableOrders() : Promise.resolve(localData().orders.filter(x => x.status === 'pending')),
  getOrder: async (orderId) => config.mode === 'api' ? api.getOrder(orderId) : localData().orders.find(x => x.id === orderId),
  listRecords: () => list('records', api.listRecords),
  getRecord: (recordId) => config.mode === 'api' ? api.getRecord(recordId) : Promise.resolve(localData().records.find(x => x.id === recordId)),
  createGrant: (recordId, data) => config.mode === 'api' ? api.createGrant(recordId, data) : Promise.reject(new Error('本机演示不能向其他人分享资料')),
  listReminders: () => list('reminders', api.listReminders),
  listMessages: () => list('messages', api.listMessages),
  listFamily: () => list('family', api.listFamily),
  getGuideProfile: () => config.mode === 'api' ? api.getGuideProfile() : Promise.resolve({ name: '周师傅', area: '东城区、朝阳区', experience: '3 年陪诊服务经验', reviewStatus: 'approved' }),
  getIncome: () => config.mode === 'api' ? api.getIncome() : Promise.resolve({ total: 2480, pending: 420, settled: 2060, items: [] }),
  getGuideReviews: () => config.mode === 'api' ? api.getGuideReviews() : Promise.resolve({ rating: 4.9, count: 126, items: [] }),
  createOrder, acceptOrder, cancelOrder, addServiceEvent, createReminder, toggleReminder, addRecord, review,
};
