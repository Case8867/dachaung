const store = require('../../utils/store');
const ui = require('../../utils/ui');
const location = require('../../utils/location');
const meeting = require('../../utils/meeting');
const session = () => require('../../config').mode === 'demo' ? ui.role() : wx.getStorageSync('sessionToken');
const choices = xs => xs.map(x => ({ ...x, label: x.name }));
Page({
  data: { step: 1, demo: ui.demo, busy: false, loading: true, error: '', patients: [], hospitals: [], departments: [], doctors: [], guides: [], role: 'user', cityLabel: '', date: '', time: '09:00',
    budgets: [{ id: '100', label: '100–200 元', min: 100, max: 200 }, { id: '200', label: '200–300 元', min: 200, max: 300 }, { id: '300', label: '300–500 元', min: 300, max: 500 }, { id: '500', label: '500–800 元', min: 500, max: 800 }],
    needs: ['无需额外协助', '需要轮椅协助', '步行较慢，请慢行', '听力不便，请耐心沟通', '需要家属同步进展'].map((label, i) => ({ id: String(i), label })),
    budgetId: '', needId: '', selected: { register: true, waiting: false, guidance: false }, serviceItemsText: '陪同挂号',
    adviceOpen: false, adviceBusy: false, symptomText: '', departmentAdvice: '', adviceError: '', meetingText: '尚未约定',
    order: { patientId: '', patientName: '', hospitalId: '', hospital: '', department: '', doctorId: '', doctorName: '', guideId: '', guideName: '', visitAt: '', meeting: { type: '', detail: '' }, serviceItems: ['陪同挂号'], notes: '', budgetMin: '', budgetMax: '' } },
  onLoad(options) { this.initial = options; const now = new Date(Date.now() + 8 * 3600000); this.setData({ role: ui.role(), minDate: now.toISOString().slice(0, 10) }); this.refresh(); },
  async refresh() {
    const area = location.get(), generation = (this.refreshGeneration || 0) + 1; this.refreshGeneration = generation; this.setData({ loading: true, error: '', cityLabel: area.label });
    try {
      const [patients, hospitals, guides] = await Promise.all([store.listPatients(), store.listHospitals(area), store.listGuides(area)]);
      if (this.refreshGeneration !== generation || area.city !== location.get().city) return;
      this.setData({ patients: choices(patients), hospitals: choices(hospitals), guides: [{ id: '', label: '平台匹配 · 由陪诊师接单' }, ...choices(guides)], loading: false, notice: (hospitals.find(h => h.notice) || {}).notice || '' });
      if (patients.length === 1) this.patient({ detail: { item: patients[0] } });
      const initial = this.initial || {};
      const guide = guides.find(g => g.id === initial.guideId); if (guide) this.guide({ detail: { item: guide } });
      const hospital = hospitals.find(h => h.id === initial.hospitalId); if (hospital) await this.hospital({ detail: { item: hospital } });
      const doctor = this.data.doctors.find(d => d.id === initial.doctorId); if (doctor) this.doctor({ detail: { item: doctor } });
      if (this.refreshGeneration === generation) this.initial = null;
    } catch (error) { if (this.refreshGeneration === generation) this.setData({ error: error.message, loading: false }); }
  },
  patient(e) { this.setData({ 'order.patientId': e.detail.item.id, 'order.patientName': e.detail.item.name }); },
  selectPatient(e) { const item = this.data.patients.find(patient => patient.id === e.currentTarget.dataset.id); if (item) this.patient({ detail: { item } }); },
  family() { this.returningFromFamily = true; ui.open('/pages/family/index'); },
  async hospital(e) {
    const h = e.detail.item;
    const keepGuide = this.data.order.guideId;
    this.invalidateAdvice();
    this.setData({ 'order.hospitalId': h.id, 'order.hospital': h.name, 'order.department': '', 'order.doctorId': '', 'order.doctorName': '', 'order.guideId': '', 'order.guideName': '', 'order.meeting': { type: '', detail: '' }, meetingText: '尚未约定', adviceOpen: false, symptomText: '', departmentAdvice: '', adviceError: '', doctors: [], departments: [], doctorLoading: true });
    const key = h.id;
    try {
      const [doctors, guides] = await Promise.all([store.listDoctors(h.id), store.listGuides({ ...location.get(), hospitalId: h.id })]);
      if (this.data.order.hospitalId !== key) return;
      this.allDoctors = doctors;
      const names = Array.from(new Set([...(h.departments || []), ...doctors.map(d => d.department)]));
      const initialGuide = guides.find(g => g.id === ((this.initial || {}).guideId || keepGuide));
      const initialDoctor = this.initial && doctors.find(d => d.id === this.initial.doctorId);
      this.setData({ departments: names.map(name => ({ id: name, label: name })), guides: [{ id: '', label: '平台匹配 · 由陪诊师接单' }, ...choices(guides)] });
      if (initialGuide) this.guide({ detail: { item: initialGuide } });
      if (initialDoctor) this.department({ detail: { item: { id: initialDoctor.department } } });
    } catch (error) { ui.notify(error); } finally { if (this.data.order.hospitalId === key) this.setData({ doctorLoading: false }); }
  },
  department(e) { const name = e.detail.item.id; this.setData({ 'order.department': name, 'order.doctorId': '', 'order.doctorName': '', doctors: [{ id: '', label: '暂不指定医生' }, ...choices((this.allDoctors || []).filter(d => d.department === name)).map(d => ({ ...d, label: d.name + ' · ' + d.title }))] }); },
  toggleAdvice() {
    if (!this.data.order.hospitalId || this.data.doctorLoading || !this.data.departments.length) return ui.notify(new Error('请先选择医院并等待科室加载'));
    this.invalidateAdvice(); this.setData({ adviceOpen: !this.data.adviceOpen });
  },
  invalidateAdvice() { this.adviceGeneration = (this.adviceGeneration || 0) + 1; this.setData({ adviceBusy: false }); },
  symptoms(e) { this.invalidateAdvice(); this.setData({ symptomText: e.detail.value, departmentAdvice: '', adviceError: '' }); },
  async askDepartment() {
    if (this.data.adviceBusy) return;
    const symptom = this.data.symptomText.trim(), hospitalId = this.data.order.hospitalId;
    if (!hospitalId || this.data.doctorLoading || !this.data.departments.length) return ui.notify(new Error('请先选择医院并等待科室加载'));
    if (!symptom) return ui.notify(new Error('请先描述主要不适或就诊需求'));
    const generation = (this.adviceGeneration || 0) + 1, token = session(); this.adviceGeneration = generation;
    const current = () => !this.hidden && generation === this.adviceGeneration && token === session() && hospitalId === this.data.order.hospitalId;
    const content = '请提供简短的就诊科室参考，不作诊断、不承诺挂号成功；有紧急就医风险时先提醒及时就医。仅从下面列出的科室中建议；不适合或信息不足时请引导医院分诊，不要编造科室。医院：' + this.data.order.hospital.slice(0, 60) + '。可选科室：' + this.data.departments.map(item => item.label).join('、').slice(0, 350) + '。用户描述：' + symptom.slice(0, 300);
    this.setData({ adviceBusy: true, adviceError: '', departmentAdvice: '' });
    try {
      const result = await store.agentReply([{ role: 'user', content }]);
      if (!current()) return;
      if (!result || typeof result.reply !== 'string' || !result.reply.trim()) throw new Error('暂未获得建议，请稍后重试');
      this.setData({ departmentAdvice: result.demo ? '演示提示：这里会展示科室建议。请描述主要不适和持续时间，再参考医院分诊意见选择科室；当前演示不提供实际分诊建议。' : result.reply.trim() });
    } catch (error) { if (current()) this.setData({ adviceError: error.message }); }
    finally { if (this.adviceGeneration === generation) this.setData({ adviceBusy: false }); }
  },
  meeting(e) { this.setData({ 'order.meeting': e.detail.value, meetingText: meeting.summary(e.detail.value) }); },
  doctor(e) { this.setData({ 'order.doctorId': e.detail.item.id, 'order.doctorName': e.detail.item.name || '' }); },
  guide(e) { this.setData({ 'order.guideId': e.detail.item.id, 'order.guideName': e.detail.item.name || '' }); },
  need(e) { this.setData({ needId: e.detail.value, 'order.notes': e.detail.item.label }); },
  budget(e) { this.setData({ budgetId: e.detail.value, 'order.budgetMin': e.detail.item.min, 'order.budgetMax': e.detail.item.max }); },
  pickDate(e) { this.setData({ date: e.detail.value, 'order.visitAt': e.detail.value + ' ' + this.data.time }); },
  pickTime(e) { this.setData({ time: e.detail.value, 'order.visitAt': this.data.date ? this.data.date + ' ' + e.detail.value : '' }); },
  toggle(e) { const key = e.currentTarget.dataset.key; const selected = { ...this.data.selected, [key]: !this.data.selected[key] }; const labels = { register: '陪同挂号', waiting: '候诊陪同', guidance: '检查引导' }; const serviceItems = Object.keys(selected).filter(k => selected[k]).map(k => labels[k]); this.setData({ selected, 'order.serviceItems': serviceItems, serviceItemsText: serviceItems.join('、') }); },
  next() { const { step, order } = this.data; if (step === 1 && !order.patientId) return ui.notify(new Error('请选择服务对象；可在用户绑定中添加家人')); if (step === 2 && (!order.hospitalId || !order.department || !order.visitAt || this.data.doctorLoading)) return ui.notify(new Error('请选择医院、科室和日期')); if (step === 2 && meeting.validate(order.meeting)) return ui.notify(new Error(meeting.validate(order.meeting))); if (step === 3 && !order.serviceItems.length) return ui.notify(new Error('请至少选择一项服务')); this.setData({ step: Math.min(step + 1, 4) }); },
  previous() { this.setData({ step: Math.max(this.data.step - 1, 1) }); },
  changeCity() { this.returningFromCity = true; ui.open('/pages/location/index'); },
  onShow() { this.hidden = false; if (this.returningFromFamily) { this.returningFromFamily = false; this.refresh(); } if (this.returningFromCity) { this.returningFromCity = false; this.invalidateAdvice(); this.setData({ 'order.hospitalId': '', 'order.hospital': '', 'order.department': '', 'order.doctorId': '', 'order.doctorName': '', 'order.guideId': '', 'order.guideName': '', 'order.meeting': { type: '', detail: '' }, meetingText: '尚未约定', adviceOpen: false, symptomText: '', departmentAdvice: '', adviceError: '', departments: [], doctors: [] }); this.refresh(); } },
  onHide() { this.hidden = true; this.invalidateAdvice(); },
  onUnload() { this.hidden = true; this.invalidateAdvice(); this.refreshGeneration = (this.refreshGeneration || 0) + 1; },
  async submit() { if (this.data.busy) return; if (!this.data.budgetId) return ui.notify(new Error('请选择预算')); this.setData({ busy: true }); try { const order = await store.createOrder({ ...this.data.order, city: location.get().city }); wx.showToast({ title: '预约已提交' }); wx.redirectTo({ url: '/pages/detail/index?id=' + encodeURIComponent(order.id) }); } catch (error) { ui.notify(error); } finally { this.setData({ busy: false }); } },
});
