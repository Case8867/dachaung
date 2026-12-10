const config = require('../config');
const api = require('./api');

// Demo credentials exist only for this runtime, never in device storage or API mode.
const demoAccounts = new Map();
const demoProofs = new Map();
let sequence = 0;

function identity(data) {
  const phone = String(data.phone || '').trim();
  if (!/^1[3-9]\d{9}$/.test(phone)) throw new Error('请输入正确的 11 位手机号');
  if (!['user', 'guide'].includes(data.role)) throw new Error('请选择用户或陪诊师身份');
  return { phone, role: data.role };
}

function checkPassword(password) {
  if (typeof password !== 'string' || !/^\S{8,32}$/.test(password)) throw new Error('密码需为 8–32 位，不能包含空格');
  return password;
}

function proofData(data) {
  if (typeof data.code !== 'string' || !/^\d{6}$/.test(data.code)) throw new Error('请输入 6 位验证码');
  if (typeof data.requestId !== 'string' || !data.requestId) throw new Error('请先获取验证码');
  return { code: data.code, requestId: data.requestId };
}

function consumeProof(data, purpose) {
  const proof = demoProofs.get(data.requestId);
  if (!proof || proof.expiresAt <= Date.now() || proof.attempts >= 5 || proof.phone !== data.phone || proof.role !== data.role || proof.purpose !== purpose) {
    throw new Error('验证码已失效，请重新获取');
  }
  proof.attempts++;
  if (proof.code !== data.code) throw new Error('验证码不正确，请重新输入');
  demoProofs.delete(data.requestId);
}

function findAccount(data) {
  const item = demoAccounts.get(data.phone);
  if (!item) throw new Error('账号不存在，请先注册');
  if (item.role !== data.role) throw new Error('账号身份不匹配，请切换登录身份');
  return item;
}

async function sendCode(data) {
  const payload = identity(data);
  if (!['login', 'register', 'reset'].includes(data.purpose)) throw new Error('验证码用途无效');
  payload.purpose = data.purpose;
  if (config.mode === 'api') return api.sendAuthCode(payload);
  const requestId = 'demo-sms-' + Date.now() + '-' + (++sequence);
  const proof = { ...payload, code: '123456', attempts: 0, expiresAt: Date.now() + 300000 };
  for (const [key, value] of demoProofs) {
    if (value.expiresAt <= Date.now() || (value.phone === proof.phone && value.role === proof.role && value.purpose === proof.purpose)) demoProofs.delete(key);
  }
  demoProofs.set(requestId, proof);
  return { requestId, resendAfter: 60, expiresIn: 300, demoCode: proof.code };
}

async function register(data) {
  const payload = { ...identity(data), password: checkPassword(data.password), ...proofData(data) };
  if (config.mode === 'api') return api.registerAccount(payload);
  consumeProof(payload, 'register');
  if (demoAccounts.has(payload.phone)) throw new Error('该手机号已注册，请直接登录');
  demoAccounts.set(payload.phone, { phone: payload.phone, role: payload.role, password: payload.password });
  return { registered: true, role: payload.role, reviewStatus: payload.role === 'guide' ? 'approved' : '' };
}

async function login(data) {
  const payload = { ...identity(data), method: data.method };
  if (data.method === 'password') payload.password = checkPassword(data.password);
  else if (data.method === 'sms') Object.assign(payload, proofData(data));
  else throw new Error('请选择验证码登录或密码登录');
  if (config.mode === 'api') return api.loginAccount(payload);
  if (payload.method === 'sms') consumeProof(payload, 'login');
  const item = findAccount(payload);
  if (payload.method === 'password' && item.password !== payload.password) throw new Error('手机号或密码不正确');
  return {
    token: 'demo-auth-' + Date.now() + '-' + (++sequence), role: item.role,
    user: { id: 'demo-account-' + item.phone, name: item.role === 'guide' ? '陪诊师' : '用户', maskedPhone: item.phone.slice(0, 3) + '****' + item.phone.slice(-4), phoneVerified: true },
  };
}

async function resetPassword(data) {
  const payload = { ...identity(data), password: checkPassword(data.password), ...proofData(data) };
  if (config.mode === 'api') return api.resetAccountPassword(payload);
  consumeProof(payload, 'reset');
  const item = findAccount(payload);
  item.password = payload.password;
  return { ok: true };
}

// 调试阶段静默登录：用本地稳定设备标识模拟微信 openid，后端据此建游客账号。
// 将来企业认证后只需把 device 换成 wx.login 的 code，接口与流程不变。
function deviceId() {
  let id = wx.getStorageSync('deviceId');
  if (!id || typeof id !== 'string') {
    id = 'dev-' + Date.now() + '-' + Math.random().toString(36).slice(2, 12);
    wx.setStorageSync('deviceId', id);
  }
  return id;
}

async function silentLogin() {
  if (config.mode !== 'api') return false;
  const token = wx.getStorageSync('sessionToken');
  if (typeof token === 'string' && token && !token.startsWith('demo-auth-')) return true;
  try {
    const session = await api.bootstrap('device:' + deviceId());
    saveSession(session, 'user');
    return true;
  } catch (error) {
    return false;
  }
}

function clearSession() {
  const token = wx.getStorageSync('sessionToken');
  const role = wx.getStorageSync('demoRole') === 'guide' ? 'guide' : 'user';
  const keys = ['agentHistory-session-' + String(token || '').slice(-12)];
  if (config.mode === 'demo') keys.push('agentHistory-' + role);
  keys.forEach(key => ['', '-conversations', '-draft', '-active'].forEach(suffix => wx.removeStorageSync(key + suffix)));
  ['sessionToken', 'sessionRole', 'sessionUser', 'verifiedPhone'].forEach(key => wx.removeStorageSync(key));
  if (config.mode === 'demo') wx.setStorageSync('demoRole', 'user');
  getApp().globalData.role = 'user';
}

function saveSession(session, expectedRole) {
  if (!session || typeof session.token !== 'string' || !session.token || !['user', 'guide'].includes(session.role)) throw new Error('登录响应无效，请稍后重试');
  if (session.role !== expectedRole) throw new Error('账号身份不匹配，请切换登录身份');
  clearSession();
  wx.setStorageSync('sessionToken', session.token);
  wx.setStorageSync('sessionRole', session.role);
  const user = session.user || {};
  wx.setStorageSync('sessionUser', { id: user.id || '', name: user.name || '', maskedPhone: user.maskedPhone || '', phoneVerified: user.phoneVerified === true });
  if (user.phoneVerified === true && user.maskedPhone) wx.setStorageSync('verifiedPhone', user.maskedPhone);
  if (config.mode === 'demo') wx.setStorageSync('demoRole', session.role);
  getApp().globalData.role = session.role;
}

function current() {
  const token = wx.getStorageSync('sessionToken');
  const valid = typeof token === 'string' && !!token && (config.mode === 'demo' ? token.startsWith('demo-auth-') : !token.startsWith('demo-auth-'));
  return { loggedIn: valid, role: valid && wx.getStorageSync('sessionRole') === 'guide' ? 'guide' : 'user', user: valid ? wx.getStorageSync('sessionUser') || {} : {} };
}

async function logout() {
  if (config.mode === 'api') {
    try { await api.request('/auth/logout', 'POST'); }
    catch (error) { if (error.statusCode !== 401) throw error; }
  }
  clearSession();
}

module.exports = { sendCode, register, login, resetPassword, saveSession, clearSession, current, logout, silentLogin };
