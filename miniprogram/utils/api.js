const config = require('../config');
const meeting = require('./meeting');

function request(path, method = 'GET', data, anonymous = false) {
  const token = wx.getStorageSync('sessionToken');
  if (!anonymous && !token) return Promise.reject(new Error('请先登录后重试'));
  return new Promise((resolve, reject) => {
    wx.request({
      url: config.baseUrl + path, method, data, timeout: 45000,
      header: { ...(token && !anonymous ? { Authorization: 'Bearer ' + token } : {}), 'Content-Type': 'application/json' },
      success(res) {
        if (!anonymous && token !== wx.getStorageSync('sessionToken')) return reject(new Error('登录状态已变更，请重新加载'));
        if (res.statusCode >= 200 && res.statusCode < 300 && res.data && res.data.code === 0) resolve(res.data.data);
        else {
          const error = new Error((res.data && res.data.message) || '服务暂不可用');
          error.statusCode = res.statusCode;
          error.code = res.data && res.data.code;
          if (res.statusCode === 401 && !anonymous && config.mode === 'api') {
            // 登录态失效：清掉本地 token 并引导重新登录，登录后回到当前页
            ['sessionToken', 'sessionRole', 'sessionUser'].forEach(key => wx.removeStorageSync(key));
            let current = '/pages/home/index';
            if (typeof getCurrentPages === 'function') {
              const pages = getCurrentPages();
              if (pages.length && pages[pages.length - 1].route) current = '/' + pages[pages.length - 1].route;
            }
            if (typeof wx.showModal === 'function') {
              wx.showModal({
                title: '登录已失效',
                content: '请重新登录后再操作',
                confirmText: '去登录',
                cancelText: '稍后',
                success(choice) {
                  if (choice.confirm) wx.navigateTo({ url: '/pages/login/index?next=' + encodeURIComponent(current) });
                },
              });
            }
          }
          reject(error);
        }
      },
      fail() { reject(new Error('网络连接失败，请稍后重试')); },
    });
  });
}

function uploadFile(path, filePath, formData, field = 'file') {
  const token = wx.getStorageSync('sessionToken');
  if (!token) return Promise.reject(new Error('请先登录后重试'));
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: config.baseUrl + path,
      filePath,
      name: field,
      formData,
      header: { Authorization: 'Bearer ' + token },
      success(res) {
        try {
          const body = JSON.parse(res.data);
          if (res.statusCode >= 200 && res.statusCode < 300 && body.code === 0) return resolve(body.data);
          const error = new Error(body.message || '上传失败');
          error.statusCode = res.statusCode;
          return reject(error);
        } catch (parseError) {
          return reject(new Error('上传失败，请重试'));
        }
      },
      fail() { reject(new Error('网络连接失败，请稍后重试')); },
    });
  });
}

function validateOrder(order) {
  if (!order.patientId) return '请选择服务对象';
  if (!order.packageId) return '请选择服务套餐';
  if (!order.hospitalId || !order.department || !order.visitAt) return '请选择医院、科室和就诊时间';
  if (order.expectedMeetTime && order.expectedMeetTime.slice(0, 10) !== order.visitAt.slice(0, 10)) return '约定见面时间需与就诊同一天';
  if (!Array.isArray(order.serviceItems)) return '服务内容缺失，请重新加载套餐';
  if (order.meeting) return meeting.validate(order.meeting) || null;
  return null;
}

function createOrder(order) {
  const error = validateOrder(order);
  return error ? Promise.reject(new Error(error)) : request('/orders', 'POST', order);
}

// 纯函数：从字节数组中提取完整 SSE 事件。
// 入参 bytes：Uint8Array 或普通字节数组（累积后的完整缓冲）。
// 返回 { events:[{type,payload}], remainder:number[] }：remainder 为未构成完整帧的尾部字节，
// 调用方应保留到下一块继续累积。
// 设计为纯函数以便 Node 单测直接验证（含 ArrayBuffer 输入与 UTF-8 跨块）。
function parseSseFrames(bytes) {
  const out = { events: [], remainder: [] };
  if (!bytes) return out;
  const arr = Array.isArray(bytes) ? bytes : Array.from(bytes);
  let text = '';
  try { text = decodeURIComponent(escape(String.fromCharCode.apply(null, arr))); }
  catch (e) { out.remainder = arr.slice(); return out; } // UTF-8 不完整，等下一块
  const frames = text.split('\n\n');
  const remainderText = frames.pop() || '';
  const consumedChars = text.length - remainderText.length;
  try {
    const consumedBytes = unescape(encodeURIComponent(text.slice(0, consumedChars))).length;
    out.remainder = arr.slice(consumedBytes);
  } catch (e) { out.remainder = []; }
  frames.forEach((frame) => {
    if (!frame.trim()) return;
    let type = 'message';
    const dataLines = [];
    frame.split(/\r?\n/).forEach((line) => {
      if (line.indexOf('event:') === 0) type = line.slice(6).trim();
      else if (line.indexOf('data:') === 0) dataLines.push(line.slice(5).trim());
    });
    if (!dataLines.length) return;
    try { out.events.push({ type, payload: JSON.parse(dataLines.join('\n')) }); } catch (e) { /* 忽略坏帧 */ }
  });
  return out;
}

// SSE 流式发消息：逐块解析 `event:` / `data:` 帧。
// 直接返回 wx.request 的 RequestTask（可 abort），事件通过回调驱动 UI：
//   onEvent({type, payload}) 每帧；onDone(payload) 完成；onError(message) 失败/断连。
// 注意：enableChunked 需较新基础库；不受支持时 onChunkReceived 不触发，
//       由 success 里的降级逻辑按"不支持流式"收尾。
function aiStreamMessage(conversationId, body, callbacks) {
  const token = wx.getStorageSync('sessionToken');
  const cb = callbacks || {};
  if (!token) { if (cb.onError) cb.onError('请先登录后重试'); return null; }
  const content = (body && body.content || '').trim();
  if (!content) { if (cb.onError) cb.onError('消息不能为空'); return null; }

  let byteBuffer = []; // 字节级累积，避免 UTF-8 多字节字符被 chunk 截断
  let finished = false;
  let gotDone = false;   // 收到 done 事件才算成功结束
  let gotError = false;  // 收到 error 事件
  const task = wx.request({
    url: config.baseUrl + '/ai/conversations/' + encodeURIComponent(conversationId) + '/messages/stream',
    method: 'POST',
    responseType: 'text',
    enableChunked: true,
    timeout: 60000,
    header: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    data: {
      content,
      clientMessageId: body.clientMessageId || '',
      useContext: !!body.useContext,
    },
    success(res) {
      if (res.statusCode === 401 && config.mode === 'api') {
        ['sessionToken', 'sessionRole', 'sessionUser'].forEach(key => wx.removeStorageSync(key));
      }
      if (finished) return;
      if (res.statusCode >= 400) {
        finished = true;
        if (cb.onError) cb.onError((res.data && res.data.message) || '服务暂不可用');
        return;
      }
      // HTTP 200 正常返回：若分块已完整收到 done，无需处理；否则是不支持分块或响应不完整
      if (gotDone) return;
      finished = true;
      if (typeof task.onChunkReceived !== 'function') {
        // 环境不支持 enableChunked：给出可操作的降级提示
        if (cb.onError) cb.onError('当前微信版本不支持流式回复，请升级微信后重试');
      } else {
        // 流已结束但未收到 done：按不完整响应处理，避免页面卡在 busy
        if (cb.onError) cb.onError('回复中断，请重试');
      }
    },
    fail(err) {
      if (!finished) { finished = true; if (cb.onError) cb.onError((err && err.errMsg) || '网络连接失败'); }
    },
  });
  if (typeof task.onChunkReceived === 'function') {
    task.onChunkReceived((chunk) => {
      // P1-1：chunk.data 可能是 ArrayBuffer，必须显式转 Uint8Array，不能直接 String()
      const data = chunk && chunk.data;
      if (data) {
        if (typeof ArrayBuffer !== 'undefined' && data instanceof ArrayBuffer) {
          const u8 = new Uint8Array(data);
          for (let i = 0; i < u8.length; i++) byteBuffer.push(u8[i]);
        } else if (typeof Uint8Array !== 'undefined' && data instanceof Uint8Array) {
          for (let i = 0; i < data.length; i++) byteBuffer.push(data[i]);
        } else if (typeof data === 'string') {
          byteBuffer = byteBuffer.concat(Array.prototype.slice.call(data));
        } else return; // 无法识别的类型，忽略
      }
      const parsed = parseSseFrames(byteBuffer);
      byteBuffer = parsed.remainder;
      parsed.events.forEach(({ type, payload }) => {
        if (typeof cb.onEvent === 'function') cb.onEvent({ type, payload });
        if (type === 'done' && !finished) { finished = true; gotDone = true; if (cb.onDone) cb.onDone(payload); }
        else if (type === 'error' && !finished) {
          finished = true; gotError = true;
          if (cb.onError) cb.onError((payload && payload.message) || 'AI 服务调用失败');
        }
      });
    });
  }
  return task;
}

module.exports = {
  request, uploadFile, validateOrder, createOrder, parseSseFrames,
  bootstrap: (code) => request('/auth/wechat', 'POST', { code }, true),
  sendAuthCode: (data) => request('/auth/sms-code', 'POST', data, true),
  loginAccount: (data) => request('/auth/login', 'POST', data, true),
  registerAccount: (data) => request('/auth/register', 'POST', data, true),
  resetAccountPassword: (data) => request('/auth/password/reset', 'POST', data, true),
  verifyPhoneNumber: (code) => request('/account/phone', 'POST', { code }),
  lookupBindingPhone: (phone) => request('/bindings/lookup-phone', 'POST', { phone }),
  listBindings: () => request('/bindings'),
  createBinding: (targetId) => request('/bindings', 'POST', { targetId }),
  createBindingInvite: () => request('/bindings/invites', 'POST'),
  redeemBindingInvite: (token) => request('/bindings/invites/redeem', 'POST', { token }),
  respondBinding: (id, action) => {
    if (!['accept', 'reject', 'revoke'].includes(action)) return Promise.reject(new Error('绑定操作无效'));
    return request('/bindings/' + encodeURIComponent(id) + '/' + action, 'POST');
  },
  listOrders: () => request('/orders'),
  listOrdersByStatus: (status) => request('/orders', 'GET', status ? { status } : undefined),
  listPackages: () => request('/packages'),
  quotePackage: (packageId) => request('/packages/' + encodeURIComponent(packageId) + '/quote'),
  listAvailableOrders: () => request('/orders/available'),
  getOrder: (id) => request('/orders/' + encodeURIComponent(id)),
  acceptOrder: (id) => request('/orders/' + encodeURIComponent(id) + '/accept'),
  rescheduleOrder: (id, data) => request('/orders/' + encodeURIComponent(id) + '/reschedule', 'PUT', data),
  changeOrderHospital: (id, data) => request('/orders/' + encodeURIComponent(id) + '/change-hospital', 'PUT', data),
  cancelOrder: (id, reason) => request('/orders/' + encodeURIComponent(id) + '/cancel', 'POST', { reason }),
  payOrder: (id) => request('/orders/' + encodeURIComponent(id) + '/payments', 'POST'),
  orderPaymentStatus: (id) => request('/orders/' + encodeURIComponent(id) + '/payment-status'),
  createFamilyPaymentRequest: (id, payerUserId) => request('/orders/' + encodeURIComponent(id) + '/family-payment-requests', 'POST', { payerUserId }),
  getFamilyPaymentRequest: (id) => request('/orders/' + encodeURIComponent(id) + '/family-payment-request'),
  payFamilyPaymentRequest: (requestId) => request('/family-payment-requests/' + encodeURIComponent(requestId) + '/pay', 'POST'),
  mockPayCallback: (payload) => request('/payments/callback/mock', 'POST', payload),
  confirmCompletion: (id) => request('/orders/' + encodeURIComponent(id) + '/completion-confirm', 'POST'),
  checkin: (id, data) => request('/orders/' + encodeURIComponent(id) + '/checkin', 'POST', data),
  manualCheckin: (id, data) => request('/orders/' + encodeURIComponent(id) + '/checkin/manual', 'POST', data),
  listPickups: (id) => request('/orders/' + encodeURIComponent(id) + '/medication-pickup-logs'),
  uploadPickup: (id, filePath, pickupAt) => uploadFile('/orders/' + encodeURIComponent(id) + '/medication-pickup-logs', filePath, { pickupAt }, 'receipt'),
  listComplaints: (id) => request('/orders/' + encodeURIComponent(id) + '/complaints'),
  createComplaint: (id, data) => request('/orders/' + encodeURIComponent(id) + '/complaints', 'POST', data),
  rematchOrder: (id) => request('/orders/' + encodeURIComponent(id) + '/rematch', 'POST'),
  upgradeQuote: (id) => request('/orders/' + encodeURIComponent(id) + '/upgrade'),
  payUpgrade: (id) => request('/orders/' + encodeURIComponent(id) + '/upgrade', 'POST'),
  listInvitations: () => request('/provider-invitations'),
  acceptInvitation: (id) => request('/provider-invitations/' + encodeURIComponent(id) + '/accept', 'POST'),
  rejectInvitation: (id) => request('/provider-invitations/' + encodeURIComponent(id) + '/reject', 'POST'),
  updateMeeting: (id, data) => request('/orders/' + encodeURIComponent(id) + '/meeting', 'PUT', data),
  confirmMeeting: (id, expectedRevision) => request('/orders/' + encodeURIComponent(id) + '/meeting/confirm', 'POST', { expectedRevision }),
  getOrderContact: (id) => request('/orders/' + encodeURIComponent(id) + '/contact'),
  listRecords: () => request('/records'),
  listPatientRecords: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/records'),
  getRecord: (id) => request('/records/' + encodeURIComponent(id)),
  createRecord: (data) => request('/records', 'POST', data),
  createUploadBatch: (data) => request('/upload-batches', 'POST', data),
  uploadBatchImage: (batchId, filePath) => uploadFile('/upload-batches/' + encodeURIComponent(batchId) + '/images', filePath, {}, 'file'),
  recognitionResult: (batchId) => request('/upload-batches/' + encodeURIComponent(batchId) + '/recognition-result'),
  confirmUploadBatch: (batchId, data) => request('/upload-batches/' + encodeURIComponent(batchId) + '/confirm', 'POST', data),
  listPendingRecords: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/records/pending'),
  updateRecordMetadata: (id, data) => request('/records/' + encodeURIComponent(id) + '/metadata', 'PUT', data),
  mergeRecordImages: (id, imageIds) => request('/records/' + encodeURIComponent(id) + '/merge-images', 'POST', { imageIds }),
  splitRecordImages: (id, imageIds) => request('/records/' + encodeURIComponent(id) + '/split-images', 'POST', { imageIds }),
  confirmRecord: (id) => request('/records/' + encodeURIComponent(id) + '/confirm', 'POST'),
  listMedicationPlans: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/medication-plans'),
  createMedicationPlan: (patientId, data) => request('/patients/' + encodeURIComponent(patientId) + '/medication-plans', 'POST', data),
  updateMedicationPlan: (planId, data) => request('/medication-plans/' + encodeURIComponent(planId), 'PUT', data),
  listMedicationTasks: (patientId, day) => request('/patients/' + encodeURIComponent(patientId) + '/medication-tasks', 'GET', day ? { day } : undefined),
  confirmMedicationTaken: (taskId) => request('/medication-tasks/' + encodeURIComponent(taskId) + '/confirm-taken', 'POST'),
  listDailyReports: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/daily-reports'),
  listRiskEvents: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/risk-events'),
  ackRiskEvent: (patientId, eventId) => request('/patients/' + encodeURIComponent(patientId) + '/risk-events/' + encodeURIComponent(eventId) + '/ack', 'POST'),
  listReminders: () => request('/reminders'),
  createReminder: (data) => request('/reminders', 'POST', data),
  listMessages: () => request('/messages'),
  submitReview: (orderId, data) => request('/orders/' + encodeURIComponent(orderId) + '/review', 'POST', data),
  addServiceEvent: (orderId, data) => request('/orders/' + encodeURIComponent(orderId) + '/events', 'POST', data),
  getGuideProfile: () => request('/guide/profile'),
  saveGuideProfile: (data) => request('/guide/profile', 'PATCH', data),
  getIncome: () => request('/guide/income'),
  getGuideReviews: () => request('/guide/reviews'),
  listPatients: () => request('/patients'),
  createPatient: (data) => request('/patients', 'POST', data),
  getPatient: (id) => request('/patients/' + encodeURIComponent(id)),
  listAuthorizations: (patientId) => request('/patients/' + encodeURIComponent(patientId) + '/authorizations'),
  grantAuthorization: (patientId, data) => request('/patients/' + encodeURIComponent(patientId) + '/authorizations', 'POST', data),
  revokeAuthorization: (patientId, authorizationId) => request('/patients/' + encodeURIComponent(patientId) + '/authorizations/' + encodeURIComponent(authorizationId), 'DELETE'),
  recommendHospitals: (data) => request('/hospitals/recommendations', 'GET', data),
  listHospitals: (data) => request('/directory/hospitals', 'GET', data),
  listHospitalBranches: (data) => request('/directory/hospital-branches', 'GET', data),
  listBranchDepartments: (branchId) => request('/branches/' + encodeURIComponent(branchId) + '/departments'),
  mapHospitals: (data) => request('/hospitals/map', 'GET', data),
  hospitalLocation: (id) => request('/hospitals/' + encodeURIComponent(id) + '/location'),
  searchDirectory: (query) => request('/directory/search', 'GET', { q: query }),
  listDoctors: (hospitalId, department) => request('/directory/doctors', 'GET', { hospitalId, department }),
  listGuides: (data) => request('/directory/guides', 'GET', data),
  reverseLocation: (data) => request('/location/reverse', 'GET', data),
  listConversations: () => request('/conversations'),
  listChatMessages: (id) => request('/orders/' + encodeURIComponent(id) + '/chat'),
  sendChatMessage: (id, content, clientId) => request('/orders/' + encodeURIComponent(id) + '/chat', 'POST', { content, clientId }),
  agentReply: (messages) => request('/agent/reply', 'POST', { messages }),

  // AI 服务端会话（M7.2.8-E）：会话 CRUD / 消息历史 / 上下文开关
  aiConversations: (status = 'ACTIVE', limit = 50) => request('/ai/conversations', 'GET', status || limit ? { status, limit } : undefined),
  aiCreateConversation: (patientId, title) => request('/ai/conversations', 'POST', { patientId, title }),
  aiGetConversation: (id) => request('/ai/conversations/' + encodeURIComponent(id)),
  aiMessages: (id, before, limit = 50) => request('/ai/conversations/' + encodeURIComponent(id) + '/messages', 'GET', before || limit ? { before, limit } : undefined),
  aiSendMessage: (id, content, clientMessageId, useContext) => request('/ai/conversations/' + encodeURIComponent(id) + '/messages', 'POST', { content, clientMessageId, useContext: !!useContext }),
  aiSetContext: (id, enabled) => request('/ai/conversations/' + encodeURIComponent(id) + '/context', 'PATCH', { enabled }),
  aiArchiveConversation: (id) => request('/ai/conversations/' + encodeURIComponent(id) + '/archive', 'POST'),
  aiDeleteConversation: (id) => request('/ai/conversations/' + encodeURIComponent(id), 'DELETE'),
  aiStreamMessage,
};
