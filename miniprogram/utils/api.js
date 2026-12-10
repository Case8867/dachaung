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

module.exports = {
  request, uploadFile, validateOrder, createOrder,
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
};
