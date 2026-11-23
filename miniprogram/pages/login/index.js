const account = require('../../utils/account');
const config = require('../../config');

Page({
  data: {
    stage: 'identity', role: 'user', mode: 'login', method: 'sms', phone: '', code: '', requestId: '',
    password: '', confirmPassword: '', showPassword: false, showConfirmPassword: false,
    busy: false, sending: false, remaining: 0, error: '', notice: '', registrationPending: false, demo: config.mode === 'demo',
  },
  onLoad(options) {
    this.active = true; this.generation = 0;
    let next = options.next || '';
    try { if (next.startsWith('%')) next = decodeURIComponent(next); } catch (_) { next = ''; }
    const allowed = /^\/pages\/(home|orders|me|form|detail|family|records|record-detail|reminders|square|service|review|guide-profile|income|guide-reviews|location|directory|chat|messages)\/index(?:\?[^#]*)?$/;
    this.returnUrl = allowed.test(next) ? next : '/pages/me/index';
  },
  onShow() { this.active = true; this.tick(); },
  onHide() {
    this.active = false; this.generation++; clearTimeout(this.timer);
    this.setData({ busy: false, sending: false });
  },
  onUnload() { this.active = false; this.generation++; clearTimeout(this.timer); },
  locked() { return this.data.busy || this.data.sending; },
  chooseRole(e) {
    if (this.locked() || !['user', 'guide'].includes(e.currentTarget.dataset.role)) return;
    this.generation++; this.resetProof();
    this.setData({ role: e.currentTarget.dataset.role, stage: 'form', mode: 'login', method: 'sms', password: '', confirmPassword: '', error: '', notice: '' });
  },
  changeIdentity() {
    if (this.locked()) return;
    this.generation++; this.resetProof();
    this.setData({ stage: 'identity', password: '', confirmPassword: '', showPassword: false, showConfirmPassword: false, error: '', notice: '' });
  },
  resetProof() {
    clearTimeout(this.timer); this.resendAt = 0;
    this.setData({ code: '', requestId: '', remaining: 0 });
  },
  setMode(e) {
    const mode = e.currentTarget.dataset.mode;
    if (this.locked() || !['login', 'register', 'reset'].includes(mode)) return;
    this.generation++; this.resetProof();
    this.setData({ mode, stage: 'form', error: '', notice: '', password: '', confirmPassword: '', showPassword: false, showConfirmPassword: false });
  },
  setMethod(e) {
    const method = e.currentTarget.dataset.method;
    if (this.locked() || !['sms', 'password'].includes(method)) return;
    this.setData({ method, password: '', error: '', notice: '', showPassword: false });
  },
  input(e) {
    if (this.locked()) return;
    const field = e.currentTarget.dataset.field;
    if (!['phone', 'code', 'password', 'confirmPassword'].includes(field)) return;
    if (field === 'phone' && e.detail.value !== this.data.phone) this.resetProof();
    this.setData({ [field]: e.detail.value, error: '', notice: '' });
  },
  togglePassword(e) {
    const key = e.currentTarget.dataset.field === 'confirmPassword' ? 'showConfirmPassword' : 'showPassword';
    this.setData({ [key]: !this.data[key] });
  },
  tick() {
    clearTimeout(this.timer);
    const remaining = Math.max(0, Math.ceil(((this.resendAt || 0) - Date.now()) / 1000));
    this.setData({ remaining });
    if (this.active && remaining) this.timer = setTimeout(() => this.tick(), 1000);
  },
  async sendCode() {
    if (this.locked() || this.data.remaining) return;
    const generation = this.generation;
    this.setData({ sending: true, error: '', notice: '' });
    try {
      const { phone, role, mode } = this.data;
      const result = await account.sendCode({ phone, role, purpose: mode });
      if (!this.active || generation !== this.generation) return;
      if (!result || typeof result.requestId !== 'string' || !result.requestId) throw new Error('未能获取验证码，请稍后重试');
      const seconds = Number(result.resendAfter);
      this.resendAt = Date.now() + (Number.isFinite(seconds) && seconds > 0 ? Math.min(seconds, 3600) : 60) * 1000;
      this.setData({ requestId: result.requestId, code: '', notice: config.mode === 'demo' ? '演示验证码：' + result.demoCode : '验证码已发送，请查看手机短信' });
      this.tick();
      if (config.mode === 'demo' && typeof wx.showModal === 'function') wx.showModal({ title: '演示验证码', content: '验证码为 ' + result.demoCode + '。本次不发送真实短信；演示账号仅在当前运行期间有效，请勿使用真实密码。', showCancel: false });
    } catch (error) { if (this.active && generation === this.generation) this.setData({ error: error.message }); }
    finally { if (this.active && generation === this.generation) this.setData({ sending: false }); }
  },
  async submit() {
    if (this.locked() || this.data.stage !== 'form') return;
    const generation = this.generation, oldToken = wx.getStorageSync('sessionToken');
    const { mode, method, phone, role, password, confirmPassword, code, requestId } = this.data;
    this.setData({ busy: true, error: '', notice: '' });
    const current = () => this.active && generation === this.generation && oldToken === wx.getStorageSync('sessionToken');
    try {
      if (mode !== 'login' && password !== confirmPassword) throw new Error('两次输入的密码不一致');
      if (mode === 'register') {
        const result = await account.register({ phone, role, password, code, requestId });
        if (!current()) return;
        if (!result || result.registered !== true || result.role !== role) throw new Error('注册响应无效，请稍后重试');
        this.resetProof();
        this.setData({ stage: 'result', registrationPending: role === 'guide' && result.reviewStatus !== 'approved', password: '', confirmPassword: '' });
      } else if (mode === 'reset') {
        const result = await account.resetPassword({ phone, role, password, code, requestId });
        if (!current()) return;
        if (!result || result.ok !== true) throw new Error('密码重置未完成，请稍后重试');
        this.resetProof();
        this.setData({ mode: 'login', method: 'password', password: '', confirmPassword: '', notice: '密码已更新，请使用新密码登录', showPassword: false, showConfirmPassword: false });
      } else {
        const result = await account.login({ phone, role, method, password, code, requestId });
        if (!current()) return;
        account.saveSession(result, role);
        this.setData({ password: '', confirmPassword: '', code: '', requestId: '' });
        wx.showToast({ title: '登录成功' });
        let base = this.returnUrl.split('?')[0];
        const unavailable = result.role === 'guide' ? ['form', 'family', 'records', 'record-detail', 'reminders', 'review'] : ['square', 'service', 'guide-profile', 'income', 'guide-reviews'];
        if (unavailable.some(name => base === '/pages/' + name + '/index')) {
          this.returnUrl = '/pages/me/index'; base = this.returnUrl;
        }
        if (['/pages/home/index', '/pages/orders/index', '/pages/me/index'].includes(base)) wx.switchTab({ url: base });
        else wx.redirectTo({ url: this.returnUrl });
      }
    } catch (error) { if (current()) this.setData({ error: error.message }); }
    finally { if (this.active && generation === this.generation) this.setData({ busy: false }); }
  },
  returnToLogin() {
    this.resetProof();
    this.setData({ stage: 'form', mode: 'login', method: 'password', password: '', confirmPassword: '', error: '', notice: '' });
  },
});
