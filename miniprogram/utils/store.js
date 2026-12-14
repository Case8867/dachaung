const config = require('../config');
const api = require('./api');
const directory = require('./directory');
const meeting = require('./meeting');
const presentation = require('./presentation');

// demo 模式只保留"目录 + 只读订单 + 最小闭环"，新功能只实现 api 分支（决策 D17）。
const DEMO_PRICES = { pkg_normal: 19900, pkg_full: 39900 };
const DEMO_CONTENT = {
  pkg_normal: ['约定地点见面', '协助官方渠道预约挂号', '排队候诊陪同', '常规取药协助'],
  pkg_full: ['约定地点见面', '协助官方渠道预约挂号', '排队候诊陪同', '检查科室引导', '检查陪同', '常规取药协助'],
};

const seed = {
  orders: [
    { id: 'demo-1', packageId: 'pkg_normal', packageName: '普通门诊陪诊', amountCents: 19900, hospital: '东城人民医院', department: '心内科', visitAt: '2026-11-05 08:30', patientName: '王阿姨', serviceItems: DEMO_CONTENT.pkg_normal, notes: '步行较慢', status: 'WAIT_SERVICE', paymentStatus: 'PAID', registrationStatus: 'BOOKED', guideId: 'guide-demo', guideName: '周师傅（示例）', meeting: { type: 'outpatient_lobby', detail: '一层服务台旁', revision: 1, confirmedBy: ['user'], updatedBy: 'user' }, events: [{ title: '陪诊师已接单', at: '2026-11-02 10:12', by: '周师傅' }] },
    { id: 'demo-2', packageId: 'pkg_normal', packageName: '普通门诊陪诊', amountCents: 19900, hospital: '市第二医院', department: '内分泌科', visitAt: '2026-10-21 09:00', patientName: '王阿姨', serviceItems: DEMO_CONTENT.pkg_normal, notes: '', status: 'COMPLETED', paymentStatus: 'PAID', registrationStatus: 'BOOKED', guideId: 'guide-demo', guideName: '周师傅（示例）', events: [{ title: '服务已完成', at: '2026-10-21 12:00', by: '周师傅' }] },
  ],
  records: [{ id: 'record-1', title: '心电图检查报告', hospital: '东城人民医院', recordDate: '2026-10-21', patientName: '王阿姨', demo: true }],
  family: [{ id: 'family-1', name: '林女士', relation: '女儿', status: 'confirmed' }, { id: 'family-2', name: '王阿姨', relation: '母亲', status: 'confirmed' }],
  reminders: [{ id: 'reminder-1', title: '复诊前准备', remindAt: '2026-11-05 07:00', content: '带医保卡、检查报告和就诊卡', done: false }],
  messages: [{ id: 'message-1', title: '陪诊订单已确认', content: '周师傅将为您提供服务', target: '/pages/detail/index?id=demo-1' }],
};

function localData() {
  const saved = wx.getStorageSync('demoData');
  if (saved && saved.orders) return { ...saved, orders: saved.orders.map(o => o.guideName && !o.guideId && o.status !== 'WAIT_PROVIDER' ? { ...o, guideId: 'guide-demo' } : o), chats: saved.chats || {} };
  const fresh = JSON.parse(JSON.stringify({ ...seed, chats: {} }));
  wx.setStorageSync('demoData', fresh);
  return fresh;
}

function save(data) { wx.setStorageSync('demoData', data); }
function list(key, remote) { return config.mode === 'api' ? remote() : Promise.resolve(localData()[key] || []); }
function now() { return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' '); }
function id() { return 'demo-' + Date.now() + '-' + Math.floor(Math.random() * 1000); }
function role() { return wx.getStorageSync('demoRole') === 'guide' ? 'guide' : 'user'; }
function requireDemoUserDataAccess() { if (config.mode === 'demo' && role() === 'guide') throw new Error('仅用户可操作个人资料'); }
function isActive(status) { return ['WAIT_SERVICE', 'IN_SERVICE'].includes(status); }
function visible(order) { return role() !== 'guide' || order.guideId === 'guide-demo' || (!order.guideId && order.status === 'WAIT_PROVIDER'); }
function participant(order) { return role() !== 'guide' || order.guideId === 'guide-demo'; }
function demoActions(order) {
  const isOwner = role() !== 'guide';
  const assigned = order.guideId === 'guide-demo';
  const status = order.status;
  return {
    canPay: isOwner && status === 'WAIT_PAYMENT',
    canCancel: isOwner && ['WAIT_PROVIDER', 'WAIT_PAYMENT', 'WAIT_SERVICE'].includes(status),
    canAccept: !isOwner && status === 'WAIT_PROVIDER',
    canService: !isOwner && assigned && isActive(status),
    canSubmitCompletion: !isOwner && assigned && status === 'IN_SERVICE',
    canConfirmCompletion: isOwner && status === 'PENDING_CONFIRM',
    canReview: isOwner && status === 'COMPLETED',
    canCall: assigned && isActive(status),
    canChat: !['COMPLETED', 'CANCELLED'].includes(status) && (isOwner || assigned),
  };
}
function demoOrder(order) {
  if (!order) return order;
  if (!participant(order)) {
    const result = {};
    for (const key of ['id', 'packageId', 'packageName', 'amountCents', 'hospitalId', 'hospital', 'city', 'department', 'visitAt', 'serviceItems', 'status', 'paymentStatus', 'registrationStatus']) result[key] = order[key];
    return presentation.order({ ...result, events: [] });
  }
  const actions = demoActions(order);
  return presentation.order({ ...order, customerName: '下单客户（示例）', actions, permissions: {
    canCall: actions.canCall,
    canEditMeeting: actions.canService || (role() !== 'guide' && ['WAIT_PROVIDER', 'WAIT_PAYMENT', 'WAIT_SERVICE', 'IN_SERVICE'].includes(order.status)),
    canConfirmMeeting: isActive(order.status) && !!order.meeting && !(order.meeting.confirmedBy || []).includes(role()),
  } });
}
function coordinatedOrder(orderId) {
  const data = localData(), order = data.orders.find(item => item.id === orderId);
  if (!order || !participant(order)) throw new Error('没有此订单的操作权限');
  return { data, order };
}

async function createOrder(order) {
  const error = api.validateOrder(order);
  if (error) throw new Error(error);
  if (config.mode === 'api') return api.createOrder(order);
  const data = localData();
  if (role() === 'guide') throw new Error('请使用用户端预约陪诊');
  const guide = order.guideId && directory.guides.find(g => g.id === order.guideId);
  if (order.guideId && !guide) throw new Error('所选陪诊师不存在');
  const amountCents = DEMO_PRICES[order.packageId] || DEMO_PRICES.pkg_normal;
  const created = {
    ...order,
    ...(order.meeting ? { meeting: { type: order.meeting.type, detail: order.meeting.detail.trim(), revision: 1, confirmedBy: ['user'], updatedBy: 'user' } } : {}),
    id: id(), status: 'WAIT_PROVIDER', paymentStatus: 'UNPAID', amountCents,
    packageName: order.packageId === 'pkg_full' ? '全程陪诊' : '普通门诊陪诊',
    serviceItems: DEMO_CONTENT[order.packageId] || DEMO_CONTENT.pkg_normal,
    guideName: guide ? guide.name : '', events: [{ title: guide ? '已向陪诊师发出预约' : '已发布陪诊需求', at: now(), by: '用户' }],
  };
  data.orders.unshift(created); save(data); return demoOrder(created);
}

async function listPackages() {
  if (config.mode === 'api') return api.listPackages();
  return [
    { packageId: 'pkg_normal', packageCode: 'normal', packageName: '普通门诊陪诊', priceCents: DEMO_PRICES.pkg_normal, priceText: '199.00', content: DEMO_CONTENT.pkg_normal, available: true },
    { packageId: 'pkg_full', packageCode: 'full', packageName: '全程陪诊', priceCents: DEMO_PRICES.pkg_full, priceText: '399.00', content: DEMO_CONTENT.pkg_full, available: true },
  ];
}

async function payOrder(orderId) {
  if (config.mode === 'api') return api.payOrder(orderId);
  const { data, order } = coordinatedOrder(orderId);
  if (order.status !== 'WAIT_PAYMENT') throw new Error('当前订单状态不可支付');
  order.paymentStatus = 'PAID';
  order.status = 'WAIT_SERVICE';
  order.events.push({ title: '支付成功，等待陪诊师履约', at: now(), by: '系统' });
  save(data); return demoOrder(order);
}

async function orderPaymentStatus(orderId) {
  if (config.mode === 'api') return api.orderPaymentStatus(orderId);
  const { order } = coordinatedOrder(orderId);
  return {
    orderStatus: order.status,
    paymentStatus: order.paymentStatus,
    amountCents: order.amountCents,
    payDeadlineAt: order.payDeadlineAt || null,
    remainingSeconds: 0,
  };
}

async function confirmCompletion(orderId) {
  if (config.mode === 'api') return api.confirmCompletion(orderId);
  const { data, order } = coordinatedOrder(orderId);
  if (order.status !== 'PENDING_CONFIRM') throw new Error('当前订单状态无需确认');
  order.status = 'COMPLETED';
  order.completedAt = now();
  order.events.push({ title: '用户已确认完成', at: now(), by: '用户' });
  save(data); return demoOrder(order);
}

async function updateMeeting(orderId, body) {
  const error = meeting.validate(body);
  if (error) throw new Error(error);
  if (!Number.isInteger(body.expectedRevision) || body.expectedRevision < 0) throw new Error('请重新加载地点后重试');
  const payload = { type: body.type, detail: body.detail.trim(), expectedRevision: body.expectedRevision };
  if (config.mode === 'api') return api.updateMeeting(orderId, payload);
  const { data, order } = coordinatedOrder(orderId);
  if (!demoOrder(order).permissions.canEditMeeting) throw new Error('当前订单不可修改地点');
  const revision = order.meeting ? order.meeting.revision : 0;
  if (revision !== body.expectedRevision) throw new Error('见面地点已更新，请重新加载后确认');
  if (order.meeting && order.meeting.type === payload.type && order.meeting.detail === payload.detail) return demoOrder(order);
  order.meeting = { type: payload.type, detail: payload.detail, revision: revision + 1, confirmedBy: [role()], updatedBy: role() };
  order.events.push({ title: '见面地点已更新', at: now(), by: role() === 'guide' ? '陪诊师' : '下单客户' });
  save(data); return demoOrder(order);
}
async function confirmMeeting(orderId, expectedRevision) {
  if (!Number.isInteger(expectedRevision) || expectedRevision < 1) throw new Error('请先约定见面地点');
  if (config.mode === 'api') return api.confirmMeeting(orderId, expectedRevision);
  const { data, order } = coordinatedOrder(orderId);
  if (!isActive(order.status)) throw new Error('当前订单不可确认地点');
  if (!order.meeting || order.meeting.revision !== expectedRevision) throw new Error('见面地点已更新，请重新加载后确认');
  if (!order.meeting.confirmedBy.includes(role())) {
    order.meeting.confirmedBy.push(role());
    order.events.push({ title: '已确认见面地点', at: now(), by: role() === 'guide' ? '陪诊师' : '下单客户' });
    save(data);
  }
  return demoOrder(order);
}
async function getOrderContact(orderId) {
  if (config.mode === 'api') return api.getOrderContact(orderId);
  const { order } = coordinatedOrder(orderId);
  if (!demoOrder(order).actions.canCall) throw new Error('接单后至服务结束前可电话联系');
  return { demo: true, role: role() === 'guide' ? 'user' : 'guide', name: role() === 'guide' ? '下单客户（示例）' : order.guideName };
}

async function acceptOrder(orderId) {
  if (config.mode === 'api') return api.acceptOrder(orderId);
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (role() !== 'guide') throw new Error('仅陪诊师可接单');
  if (order && order.guideId && order.guideId !== 'guide-demo') throw new Error('此预约已指定其他陪诊师');
  if (!order || order.status !== 'WAIT_PROVIDER') throw new Error('订单已被接单或不可接单');
  order.status = 'WAIT_PAYMENT'; order.guideName = '周师傅（示例）'; order.guideId = 'guide-demo';
  order.events.push({ title: '陪诊师已确认预约', at: now(), by: '周师傅' }); save(data); return demoOrder(order);
}

async function cancelOrder(orderId) {
  if (config.mode === 'api') return api.cancelOrder(orderId, '用户取消');
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (role() === 'guide') throw new Error('请使用用户端取消预约');
  if (!order || !['WAIT_PROVIDER', 'WAIT_PAYMENT', 'WAIT_SERVICE'].includes(order.status)) throw new Error('当前订单不可取消');
  order.status = 'CANCELLED';
  if (order.paymentStatus === 'PAID') order.paymentStatus = 'REFUNDED';
  order.events.push({ title: '订单已取消', at: now(), by: '用户' }); save(data); return demoOrder(order);
}

async function addServiceEvent(orderId, title, payload) {
  if (config.mode === 'api') return api.addServiceEvent(orderId, { title, ...(payload || {}) });
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (role() !== 'guide' || (order && order.guideId !== 'guide-demo')) throw new Error('仅接单陪诊师可记录服务');
  if (!order || !['WAIT_SERVICE', 'IN_SERVICE'].includes(order.status)) throw new Error('当前订单不能记录服务');
  const arrived = order.events.some(event => event.title === '陪诊师已到达医院');
  const started = order.events.some(event => event.title === '陪诊服务已开始');
  if (!['到达医院', '开始陪诊', '添加服务节点', '完成交接'].includes(title)) throw new Error('不支持的服务节点');
  if (title === '到达医院' && (order.status !== 'WAIT_SERVICE' || arrived)) throw new Error('已记录到达医院');
  if (title === '开始陪诊' && (!arrived || started)) throw new Error('请先记录到达医院');
  if (['添加服务节点', '完成交接'].includes(title) && !started) throw new Error('请先开始陪诊');
  order.status = title === '完成交接' ? 'PENDING_CONFIRM' : 'IN_SERVICE';
  const labels = { 到达医院: '陪诊师已到达医院', 开始陪诊: '陪诊服务已开始', 添加服务节点: '陪诊师记录服务节点', 完成交接: '陪诊师已提交服务完成记录' };
  order.events.push({ title: labels[title], at: now(), by: '周师傅' }); save(data); return demoOrder(order);
}

async function createReminder(reminder) {
  if (config.mode === 'api') return api.createReminder(reminder);
  requireDemoUserDataAccess();
  const data = localData(), created = { ...reminder, id: id(), done: false };
  data.reminders.unshift(created); save(data); return created;
}

async function toggleReminder(reminderId) {
  if (config.mode === 'api') return api.request('/reminders/' + encodeURIComponent(reminderId) + '/complete', 'POST');
  requireDemoUserDataAccess();
  const data = localData(), reminder = data.reminders.find(x => x.id === reminderId);
  if (reminder) { reminder.done = !reminder.done; save(data); }
  return reminder;
}

async function addRecord(record) {
  if (config.mode === 'api') return api.createRecord(record);
  requireDemoUserDataAccess();
  const data = localData(), created = { ...record, id: id(), demo: true };
  data.records.unshift(created); save(data); return created;
}

async function review(orderId, body) {
  if (config.mode === 'api') return api.submitReview(orderId, body);
  requireDemoUserDataAccess();
  const data = localData(), order = data.orders.find(x => x.id === orderId);
  if (!order || order.status !== 'COMPLETED' || order.review) throw new Error('当前订单不能评价');
  order.review = body; save(data); return demoOrder(order);
}

function chatOrder(orderId) {
  const order = localData().orders.find(x => x.id === orderId);
  if (!order || !order.guideId || !visible(order)) throw new Error('订单不存在或尚未选择陪诊师');
  return order;
}
async function listChatMessages(orderId) {
  if (config.mode === 'api') return api.listChatMessages(orderId);
  chatOrder(orderId);
  return (localData().chats[orderId] || []).map(m => ({ ...m, mine: m.senderRole === role() }));
}
async function sendChatMessage(orderId, content, clientId) {
  if (typeof content !== 'string' || !content.trim() || content.trim().length > 1000) throw new Error('请输入 1–1000 字聊天内容');
  if (config.mode === 'api') return api.sendChatMessage(orderId, content.trim(), clientId);
  const order = chatOrder(orderId);
  if (['CANCELLED', 'COMPLETED'].includes(order.status)) throw new Error('订单已结束，仅可查看聊天记录');
  const data = localData(), messages = data.chats[orderId] || [];
  let message = messages.find(m => m.clientId === clientId && m.senderRole === role());
  if (!message) { message = { id: id(), content: content.trim(), clientId, senderRole: role(), senderName: role() === 'guide' ? '周师傅（示例）' : '用户（示例）', at: now() }; messages.push(message); }
  data.chats[orderId] = messages; save(data); return { ...message, mine: true };
}
async function agentReply(messages) {
  if (config.mode === 'api') return api.agentReply(messages);
  return { reply: '您可以先选择所在城市，再选择医院、科室和医生；需要陪诊时，可在「找陪诊师」中发起预约。就诊时请携带身份证、医保卡和既往检查资料。', demo: true };
}

// AI 服务端会话（E 阶段）：demo 模式不提供服务端会话，统一拒绝并提示切换 API。
function requireApi(feature) {
  if (config.mode === 'api') return null;
  return new Error(feature + '需要连接服务端，请在配置中切换为 API 模式');
}
function aiConversations(status, limit) { const e = requireApi('会话列表'); return e ? Promise.reject(e) : api.aiConversations(status, limit); }
function aiCreateConversation(patientId, title) { const e = requireApi('新建会话'); return e ? Promise.reject(e) : api.aiCreateConversation(patientId, title); }
function aiGetConversation(id) { const e = requireApi('会话详情'); return e ? Promise.reject(e) : api.aiGetConversation(id); }
function aiMessages(id, before, limit) { const e = requireApi('历史消息'); return e ? Promise.reject(e) : api.aiMessages(id, before, limit); }
function aiSendMessage(id, content, clientMessageId, useContext) { const e = requireApi('发送消息'); return e ? Promise.reject(e) : api.aiSendMessage(id, content, clientMessageId, useContext); }
function aiStreamMessage(id, body, callbacks) {
  const e = requireApi('流式回复');
  if (e) { if (callbacks && callbacks.onError) callbacks.onError(e.message); return null; }
  return api.aiStreamMessage(id, body, callbacks);
}
function aiSetContext(id, enabled) { const e = requireApi('健康上下文开关'); return e ? Promise.reject(e) : api.aiSetContext(id, enabled); }
function aiArchiveConversation(id) { const e = requireApi('归档会话'); return e ? Promise.reject(e) : api.aiArchiveConversation(id); }
function aiDeleteConversation(id) { const e = requireApi('删除会话'); return e ? Promise.reject(e) : api.aiDeleteConversation(id); }

module.exports = {
  mode: config.mode,
  listOrders: () => config.mode === 'api' ? api.listOrders() : Promise.resolve(localData().orders.filter(visible).map(demoOrder)),
  verifyPhoneNumber: (code) => config.mode === 'api' ? api.verifyPhoneNumber(code) : Promise.reject(new Error('账号服务暂不可用')),
  lookupBindingPhone: (phone) => config.mode === 'api' ? api.lookupBindingPhone(phone) : Promise.reject(new Error('账号服务暂不可用')),
  listBindings: () => config.mode === 'api' ? api.listBindings() : Promise.resolve({ incoming: [], outgoing: [] }),
  createBinding: (targetId) => config.mode === 'api' ? api.createBinding(targetId) : Promise.reject(new Error('账号服务暂不可用')),
  createBindingInvite: () => config.mode === 'api' ? api.createBindingInvite() : Promise.reject(new Error('账号服务暂不可用')),
  redeemBindingInvite: (token) => config.mode === 'api' ? api.redeemBindingInvite(token) : Promise.reject(new Error('账号服务暂不可用')),
  respondBinding: (id, action) => config.mode === 'api' ? api.respondBinding(id, action) : Promise.reject(new Error('账号服务暂不可用')),
  listAvailableOrders: () => config.mode === 'api' ? api.listAvailableOrders() : Promise.resolve(localData().orders.filter(x => x.status === 'WAIT_PROVIDER' && visible(x)).map(demoOrder)),
  getOrder: async (orderId) => config.mode === 'api' ? api.getOrder(orderId) : demoOrder(localData().orders.find(x => x.id === orderId && visible(x))),
  listPackages,
  payOrder,
  orderPaymentStatus,
  confirmCompletion,
  checkin: (orderId, data) => config.mode === 'api' ? api.checkin(orderId, data) : Promise.reject(new Error('敬请连接服务后打卡')),
  manualCheckin: (orderId, data) => config.mode === 'api' ? api.manualCheckin(orderId, data) : Promise.reject(new Error('敬请连接服务后补录')),
  listPickups: (orderId) => config.mode === 'api' ? api.listPickups(orderId) : Promise.resolve([]),
  uploadPickup: (orderId, filePath, pickupAt) => config.mode === 'api' ? api.uploadPickup(orderId, filePath, pickupAt) : Promise.reject(new Error('敬请连接服务后上传凭证')),
  listComplaints: (orderId) => config.mode === 'api' ? api.listComplaints(orderId) : Promise.resolve([]),
  createComplaint: (orderId, data) => config.mode === 'api' ? api.createComplaint(orderId, data) : Promise.reject(new Error('敬请连接服务后投诉')),
  rematchOrder: (orderId) => config.mode === 'api' ? api.rematchOrder(orderId) : Promise.reject(new Error('敬请连接服务后重新匹配')),
  upgradeQuote: (orderId) => config.mode === 'api' ? api.upgradeQuote(orderId) : Promise.reject(new Error('敬请连接服务后升级套餐')),
  payUpgrade: (orderId) => config.mode === 'api' ? api.payUpgrade(orderId) : Promise.reject(new Error('敬请连接服务后升级套餐')),
  createFamilyPaymentRequest: (orderId, payerUserId) => config.mode === 'api' ? api.createFamilyPaymentRequest(orderId, payerUserId) : Promise.reject(new Error('敬请连接服务后代付')),
  getFamilyPaymentRequest: (orderId) => config.mode === 'api' ? api.getFamilyPaymentRequest(orderId) : Promise.resolve(null),
  payFamilyPaymentRequest: (requestId) => config.mode === 'api' ? api.payFamilyPaymentRequest(requestId) : Promise.reject(new Error('敬请连接服务后代付')),
  mockPayCallback: (payload) => config.mode === 'api' ? api.mockPayCallback(payload) : Promise.resolve({ handled: true }),
  listInvitations: () => config.mode === 'api' ? api.listInvitations() : Promise.resolve([]),
  acceptInvitation: (inviteId) => config.mode === 'api' ? api.acceptInvitation(inviteId) : Promise.reject(new Error('敬请连接服务后接单')),
  rejectInvitation: (inviteId) => config.mode === 'api' ? api.rejectInvitation(inviteId) : Promise.reject(new Error('敬请连接服务后接单')),
  listRecords: () => config.mode === 'demo' && role() === 'guide' ? Promise.resolve([]) : list('records', api.listRecords),
  createUploadBatch: (data) => config.mode === 'api' ? api.createUploadBatch(data) : Promise.reject(new Error('敬请连接服务后上传')),
  uploadBatchImage: (batchId, filePath) => config.mode === 'api' ? api.uploadBatchImage(batchId, filePath) : Promise.reject(new Error('敬请连接服务后上传')),
  confirmUploadBatch: (batchId, data) => config.mode === 'api' ? api.confirmUploadBatch(batchId, data) : Promise.reject(new Error('敬请连接服务后上传')),
  listPendingRecords: (patientId) => config.mode === 'api' ? api.listPendingRecords(patientId) : Promise.resolve([]),
  patientRecords: (patientId) => config.mode === 'api' ? api.listPatientRecords(patientId) : list('records', api.listRecords),
  updateRecordMetadata: (id, data) => config.mode === 'api' ? api.updateRecordMetadata(id, data) : Promise.reject(new Error('敬请连接服务后修改')),
  mergeRecordImages: (id, imageIds) => config.mode === 'api' ? api.mergeRecordImages(id, imageIds) : Promise.reject(new Error('敬请连接服务后合并')),
  splitRecordImages: (id, imageIds) => config.mode === 'api' ? api.splitRecordImages(id, imageIds) : Promise.reject(new Error('敬请连接服务后拆分')),
  confirmRecord: (id) => config.mode === 'api' ? api.confirmRecord(id) : Promise.reject(new Error('敬请连接服务后确认归档')),
  listMedicationPlans: (patientId) => config.mode === 'api' ? api.listMedicationPlans(patientId) : Promise.resolve([]),
  createMedicationPlan: (patientId, data) => config.mode === 'api' ? api.createMedicationPlan(patientId, data) : Promise.reject(new Error('敬请连接服务后添加用药计划')),
  listMedicationTasks: (patientId, day) => config.mode === 'api' ? api.listMedicationTasks(patientId, day) : Promise.resolve([]),
  confirmMedicationTaken: (taskId) => config.mode === 'api' ? api.confirmMedicationTaken(taskId) : Promise.reject(new Error('敬请连接服务后确认服药')),
  listDailyReports: (patientId) => config.mode === 'api' ? api.listDailyReports(patientId) : Promise.resolve([]),
  listRiskEvents: (patientId) => config.mode === 'api' ? api.listRiskEvents(patientId) : Promise.resolve([]),
  ackRiskEvent: (patientId, eventId) => config.mode === 'api' ? api.ackRiskEvent(patientId, eventId) : Promise.reject(new Error('敬请连接服务后处理风险提醒')),
  getRecord: (recordId) => config.mode === 'demo' && role() === 'guide' ? Promise.resolve(undefined) : config.mode === 'api' ? api.getRecord(recordId) : Promise.resolve(localData().records.find(x => x.id === recordId)),
  listReminders: () => config.mode === 'demo' && role() === 'guide' ? Promise.resolve([]) : list('reminders', api.listReminders),
  listMessages: () => list('messages', api.listMessages),
  getGuideProfile: () => config.mode === 'api' ? api.getGuideProfile() : Promise.resolve({ name: '周师傅', area: '东城区、朝阳区', experience: '3 年陪诊服务经验', reviewStatus: 'approved' }),
  getIncome: () => config.mode === 'api' ? api.getIncome() : Promise.resolve({ total: 0, gross: 0, commission: 0, pending: 0, settled: 0, items: [] }),
  getGuideReviews: () => config.mode === 'api' ? api.getGuideReviews() : Promise.resolve({ rating: 4.9, count: 126, items: [] }),
  listPatients: () => config.mode === 'api' ? api.listPatients() : Promise.resolve([{ id: 'self', name: '本人', relation: 'self', isSelf: true, owned: true, permissions: [] }]),
  createPatient: (data) => config.mode === 'api' ? api.createPatient(data) : Promise.reject(new Error('敬请连接服务后添加就诊人')),
  getPatient: (id) => config.mode === 'api' ? api.getPatient(id) : Promise.reject(new Error('敬请连接服务后查看就诊人')),
  listAuthorizations: (patientId) => config.mode === 'api' ? api.listAuthorizations(patientId) : Promise.resolve([]),
  grantAuthorization: (patientId, data) => config.mode === 'api' ? api.grantAuthorization(patientId, data) : Promise.reject(new Error('敬请连接服务后授权')),
  revokeAuthorization: (patientId, authorizationId) => config.mode === 'api' ? api.revokeAuthorization(patientId, authorizationId) : Promise.reject(new Error('敬请连接服务后授权')),
  recommendHospitals: (data) => config.mode === 'api' ? api.recommendHospitals(data) : Promise.resolve([]),
  listHospitals: (location) => config.mode === 'api' ? api.listHospitals(location) : Promise.resolve(directory.hospitals.filter(h => directory.sameCity(h.city, location.city))),
  listHospitalBranches: (params) => config.mode === 'api' ? api.listHospitalBranches(params) : Promise.resolve([]),
  listBranchDepartments: (branchId) => config.mode === 'api' ? api.listBranchDepartments(branchId) : Promise.resolve([]),
  mapHospitals: (params) => config.mode === 'api' ? api.mapHospitals(params) : Promise.resolve({ items: [], total: 0, limit: 100, truncated: false }),
  hospitalLocation: (id) => config.mode === 'api' ? api.hospitalLocation(id) : Promise.resolve(null),
  searchDirectory: (query) => {
    const q = String(query || '').trim().toLocaleLowerCase();
    if (!q) return Promise.resolve([]);
    if (config.mode === 'api') return api.searchDirectory(q);
    const matchingHospitals = directory.hospitals.filter(h => h.name.toLocaleLowerCase().includes(q) || h.city.toLocaleLowerCase().includes(q));
    const matchingCities = directory.cities.filter(c => c.city.toLocaleLowerCase().includes(q) || matchingHospitals.some(h => h.city === c.city)).map(c => ({ id: 'city:' + c.city, type: 'city', city: c.city, label: c.city, address: '按城市查看医院和陪诊师' }));
    const hospitalResults = matchingHospitals.map(h => ({ ...h, type: 'hospital', label: h.name }));
    return Promise.resolve([...matchingCities, ...hospitalResults].slice(0, 20));
  },
  listDoctors: (hospitalId, department) => config.mode === 'api' ? api.listDoctors(hospitalId, department) : Promise.resolve(directory.doctors.filter(d => d.hospitalId === hospitalId && (!department || d.department === department))),
  listGuides: (location) => config.mode === 'api' ? api.listGuides(location) : Promise.resolve(directory.guides.filter(g => directory.sameCity(g.city, location.city) && (!location.hospitalId || g.hospitalIds.includes(location.hospitalId)))),
  listConversations: async () => config.mode === 'api' ? api.listConversations() : localData().orders.filter(o => o.guideId && visible(o)).map(o => ({ id: o.id, title: role() === 'guide' ? o.patientName : o.guideName, subtitle: o.hospital, status: o.status })),
  listChatMessages, sendChatMessage, agentReply,
  aiConversations, aiCreateConversation, aiGetConversation, aiMessages, aiSendMessage,
  aiStreamMessage, aiSetContext, aiArchiveConversation, aiDeleteConversation,
  createOrder, acceptOrder, cancelOrder, addServiceEvent, createReminder, toggleReminder, addRecord, review,
  updateMeeting, confirmMeeting, getOrderContact,
};
