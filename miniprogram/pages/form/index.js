const store = require('../../utils/store');
const ui = require('../../utils/ui');
const location = require('../../utils/location');
const meeting = require('../../utils/meeting');
const session = () => require('../../config').mode === 'demo' ? ui.role() : wx.getStorageSync('sessionToken');
const choices = xs => xs.map(x => ({ ...x, label: x.name }));

const REGISTRATION_OPTIONS = [
  { id: 'NOT_STARTED', label: '尚未预约，需要协助挂号' },
  { id: 'BOOKED', label: '已预约成功，只需陪诊' },
];
const NEED_OPTIONS = [
  { id: '0', label: '无需额外协助' },
  { id: '1', label: '需要轮椅协助' },
  { id: '2', label: '步行较慢，请慢行' },
  { id: '3', label: '听力不便，请耐心沟通' },
  { id: '4', label: '需要家属同步进展' },
];

Page({
  data: {
    step: 1, demo: ui.demo, busy: false, loading: true, error: '', role: 'user',
    patients: [], hospitals: [], departments: [], doctors: [], guides: [], packages: [],
    cityLabel: '', date: '', time: '09:00', meetTime: '09:00',
    registrationOptions: REGISTRATION_OPTIONS, needOptions: NEED_OPTIONS, needId: '',
    registrationStatus: 'NOT_STARTED', registrationLabel: REGISTRATION_OPTIONS[0].label,
    selectedPackageId: '', packageName: '', amountText: '', packageContent: [],
    adviceOpen: false, adviceBusy: false, symptomText: '', departmentAdvice: '', adviceError: '',
    meetingText: '门诊楼入口',
    order: {
      patientId: '', patientName: '', packageId: '', packageName: '', amountCents: 0,
      hospitalId: '', hospital: '', hospitalBranchId: '', hospitalBranchName: '',
      department: '', doctorId: '', doctorName: '',
      guideId: '', guideName: '', visitAt: '', expectedMeetTime: '', departureAddress: '',
      registrationStatus: 'NOT_STARTED', patientNeeds: '', notes: '', serviceItems: [],
      providerPickMode: 'platform', summaryShareConsent: false, providerUploadConsent: false,
      medicationPickupConsent: false, meeting: { type: 'outpatient_lobby', detail: '' },
    },
  },
  onLoad(options) {
    this.initial = options;
    const now = new Date(Date.now() + 8 * 3600000);
    this.setData({ role: ui.role(), minDate: now.toISOString().slice(0, 10) });
    this.refresh();
  },
  async refresh() {
    const area = location.get(), generation = (this.refreshGeneration || 0) + 1;
    this.refreshGeneration = generation;
    this.setData({ loading: true, error: '', cityLabel: area.label });
    try {
      const [patients, hospitals, guides, packages] = await Promise.all([
        store.listPatients(), store.listHospitals(area), store.listGuides(area), store.listPackages(),
      ]);
      if (this.refreshGeneration !== generation || area.city !== location.get().city) return;
      this.setData({
        patients: choices(patients),
        hospitals: choices(hospitals),
        guides: [{ id: '', label: '平台帮我找陪诊师' }, ...choices(guides)],
        packages: packages.map(item => ({ ...item, label: item.packageName, contentText: (item.content || []).join('、') })),
        loading: false,
        notice: (hospitals.find(h => h.notice) || {}).notice || '',
      });
      if (patients.length === 1) this.patient({ detail: { item: patients[0] } });
      const initial = this.initial || {};
      if (!this.data.selectedPackageId && packages.length) this.selectPackageById(packages[0].packageId);
      const guide = guides.find(g => g.id === initial.guideId);
      if (guide) this.guide({ detail: { item: guide } });
      const hospital = hospitals.find(h => h.id === initial.hospitalId);
      if (hospital) await this.hospital({ detail: { item: { ...hospital, branchId: initial.branchId || hospital.branchId || '', branchName: initial.branchName || hospital.branchName || '' } } });
      const doctor = this.data.doctors.find(d => d.id === initial.doctorId);
      if (doctor) this.doctor({ detail: { item: doctor } });
      if (this.refreshGeneration === generation) this.initial = null;
    } catch (error) {
      if (this.refreshGeneration === generation) this.setData({ error: error.message, loading: false });
    }
  },
  selectPackageById(packageId) {
    const item = this.data.packages.find(p => p.packageId === packageId);
    if (!item) return;
    this.setData({
      selectedPackageId: item.packageId,
      packageName: item.packageName,
      amountText: item.priceText || (item.priceCents ? (item.priceCents / 100).toFixed(2) : ''),
      packageContent: item.content || [],
      'order.packageId': item.packageId,
      'order.packageName': item.packageName,
      'order.amountCents': item.priceCents || 0,
      'order.serviceItems': item.content || [],
    });
  },
  selectPackage(e) {
    const packageId = e.currentTarget.dataset.id;
    const item = this.data.packages.find(p => p.packageId === packageId);
    if (item && item.available === false) return ui.notify(new Error('该套餐价格尚未配置，暂不可选择'));
    this.selectPackageById(packageId);
  },
  patient(e) { this.setData({ 'order.patientId': e.detail.item.id, 'order.patientName': e.detail.item.name }); },
  addPatient() {
    if (this.data.busy) return;
    wx.showModal({
      title: '添加就诊人', editable: true, placeholderText: '填写就诊人姓名，例如 张阿姨', confirmText: '添加',
      success: result => {
        if (!result.confirm) return;
        const name = String(result.content || '').trim();
        if (!name) return ui.notify(new Error('请填写就诊人姓名'));
        if (name.length > 20) return ui.notify(new Error('姓名请控制在 20 字以内'));
        store.createPatient({ displayName: name, relationToOwner: '家人' })
          .then(profile => {
            this.setData({ patients: [...this.data.patients, { ...profile, label: profile.name }] });
            this.patient({ detail: { item: profile } });
            wx.showToast({ title: '已添加就诊人' });
          })
          .catch(ui.notify);
      },
    });
  },
  selectPatient(e) {
    const item = this.data.patients.find(patient => patient.id === e.currentTarget.dataset.id);
    if (item) this.patient({ detail: { item } });
  },
  family() { this.returningFromFamily = true; ui.open('/pages/family/index'); },
  async hospital(e) {
    const h = e.detail.item;
    const keepGuide = this.data.order.guideId;
    const hospitalId = h.hospitalId || h.id;
    const branchId = h.branchId || h.hospitalBranchId || '';
    this.invalidateAdvice();
    this.setData({
      'order.hospitalId': hospitalId, 'order.hospital': h.hospitalName || h.name,
      'order.hospitalBranchId': branchId, 'order.hospitalBranchName': h.branchName || '',
      'order.department': '', 'order.doctorId': '', 'order.doctorName': '',
      'order.guideId': '', 'order.guideName': '',
      'order.meeting': { type: 'outpatient_lobby', detail: '' }, meetingText: '门诊楼入口',
      adviceOpen: false, symptomText: '', departmentAdvice: '', adviceError: '',
      doctors: [], departments: [], doctorLoading: true,
    });
    const key = hospitalId + '|' + branchId;
    try {
      const [doctors, guides, branchDepartments] = await Promise.all([
        store.listDoctors(hospitalId),
        store.listGuides({ ...location.get(), hospitalId }),
        branchId ? store.listBranchDepartments(branchId) : Promise.resolve([]),
      ]);
      if (this.data.order.hospitalId + '|' + this.data.order.hospitalBranchId !== key) return;
      this.allDoctors = doctors;
      const names = branchId
        ? branchDepartments.map(item => item.name)
        : Array.from(new Set([...(h.departments || []), ...doctors.map(d => d.department)]));
      const initialGuide = guides.find(g => g.id === ((this.initial || {}).guideId || keepGuide));
      const initialDoctor = this.initial && doctors.find(d => d.id === this.initial.doctorId);
      this.setData({
        departments: names.map(name => ({ id: name, label: name })),
        guides: [{ id: '', label: '平台帮我找陪诊师' }, ...choices(guides)],
      });
      if (initialGuide) this.guide({ detail: { item: initialGuide } });
      if (initialDoctor && names.includes(initialDoctor.department)) this.department({ detail: { item: { id: initialDoctor.department } } });
    } catch (error) { ui.notify(error); }
    finally { if (this.data.order.hospitalId + '|' + this.data.order.hospitalBranchId === key) this.setData({ doctorLoading: false }); }
  },
  department(e) {
    const name = e.detail.item.id;
    this.setData({
      'order.department': name, 'order.doctorId': '', 'order.doctorName': '',
      doctors: [{ id: '', label: '暂不指定医生' }, ...choices((this.allDoctors || []).filter(d => d.department === name)).map(d => ({ ...d, label: d.name + ' · ' + d.title }))],
    });
  },
  toggleAdvice() {
    if (!this.data.order.hospitalId || this.data.doctorLoading || !this.data.departments.length) return ui.notify(new Error('请先选择医院并等待科室加载'));
    this.invalidateAdvice();
    this.setData({ adviceOpen: !this.data.adviceOpen });
  },
  invalidateAdvice() { this.adviceGeneration = (this.adviceGeneration || 0) + 1; this.setData({ adviceBusy: false }); },
  symptoms(e) { this.invalidateAdvice(); this.setData({ symptomText: e.detail.value, departmentAdvice: '', adviceError: '' }); },
  async askDepartment() {
    if (this.data.adviceBusy) return;
    const symptom = this.data.symptomText.trim(), hospitalId = this.data.order.hospitalId;
    if (!hospitalId || this.data.doctorLoading || !this.data.departments.length) return ui.notify(new Error('请先选择医院并等待科室加载'));
    if (!symptom) return ui.notify(new Error('请先描述主要不适或就诊需求'));
    const generation = (this.adviceGeneration || 0) + 1, token = session();
    this.adviceGeneration = generation;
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
  guide(e) {
    const item = e.detail.item;
    this.setData({
      'order.guideId': item.id, 'order.guideName': item.name || '',
      'order.providerPickMode': item.id ? 'direct' : 'platform',
    });
  },
  registration(e) {
    const item = e.detail.item;
    this.setData({ registrationStatus: item.id, registrationLabel: item.label, 'order.registrationStatus': item.id });
  },
  need(e) { this.setData({ needId: e.detail.value, 'order.patientNeeds': e.detail.item.label }); },
  departure(e) { this.setData({ 'order.departureAddress': e.detail.value }); },
  notes(e) { this.setData({ 'order.notes': e.detail.value }); },
  consent(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ ['order.' + key]: e.detail.value });
  },
  pickDate(e) { this.setData({ date: e.detail.value, 'order.visitAt': e.detail.value + ' ' + this.data.time }); },
  pickTime(e) { this.setData({ time: e.detail.value, 'order.visitAt': this.data.date ? this.data.date + ' ' + e.detail.value : '' }); },
  pickMeetTime(e) { this.setData({ meetTime: e.detail.value, 'order.expectedMeetTime': this.data.date ? this.data.date + ' ' + e.detail.value : '' }); },
  next() {
    const { step, order } = this.data;
    if (step === 1 && !order.patientId) return ui.notify(new Error('请选择服务对象；可在绑定管理中代建档'));
    if (step === 2 && (!order.hospitalId || !order.department || !order.visitAt || this.data.doctorLoading)) return ui.notify(new Error('请选择医院、科室和日期'));
    if (step === 2 && meeting.validate(order.meeting)) return ui.notify(new Error(meeting.validate(order.meeting)));
    if (step === 3 && !order.packageId) return ui.notify(new Error('请选择服务套餐'));
    this.setData({ step: Math.min(step + 1, 4) });
  },
  previous() { this.setData({ step: Math.max(this.data.step - 1, 1) }); },
  changeCity() { this.returningFromCity = true; ui.open('/pages/location/index'); },
  openHospitalPicker() { ui.open('/pages/hospital-picker/index'); },
  applySelectedHospital(storageKey) {
    const picked = wx.getStorageSync(storageKey);
    if (!picked || !(picked.hospitalId || picked.id) || !picked.branchId) return;
    wx.removeStorageSync(storageKey);
    this.invalidateAdvice();
    this.setData({ step: 2 });
    this.hospital({ detail: { item: {
      id: picked.hospitalId || picked.id,
      name: picked.hospitalName || picked.name,
      city: picked.city || location.get().city,
      address: picked.address || '',
      branchId: picked.branchId,
      branchName: picked.branchName || '',
    } } });
  },
  applyMapSelection() { this.applySelectedHospital('mapSelectedHospital'); },
  applyHospitalPickerSelection() { this.applySelectedHospital('hospitalPickerSelected'); },
  onShow() {
    this.hidden = false;
    this.applyMapSelection();
    this.applyHospitalPickerSelection();
    if (this.returningFromFamily) { this.returningFromFamily = false; this.refresh(); }
    if (this.returningFromCity) {
      this.returningFromCity = false;
      this.invalidateAdvice();
      this.setData({
        'order.hospitalId': '', 'order.hospital': '', 'order.hospitalBranchId': '', 'order.hospitalBranchName': '', 'order.department': '', 'order.doctorId': '',
        'order.doctorName': '', 'order.guideId': '', 'order.guideName': '',
        'order.meeting': { type: 'outpatient_lobby', detail: '' }, meetingText: '门诊楼入口',
        adviceOpen: false, symptomText: '', departmentAdvice: '', adviceError: '', departments: [], doctors: [],
      });
      this.refresh();
    }
  },
  onHide() { this.hidden = true; this.invalidateAdvice(); },
  onUnload() { this.hidden = true; this.invalidateAdvice(); this.refreshGeneration = (this.refreshGeneration || 0) + 1; },
  async submit() {
    if (this.data.busy) return;
    const { order } = this.data;
    if (!order.packageId) return ui.notify(new Error('请选择服务套餐'));
    if (!order.amountCents) return ui.notify(new Error('套餐价格尚未配置，暂不可下单'));
    this.setData({ busy: true });
    try {
      const created = await store.createOrder({ ...order, city: location.get().city });
      wx.showToast({ title: '预约已提交' });
      wx.redirectTo({ url: '/pages/detail/index?id=' + encodeURIComponent(created.id) });
    } catch (error) { ui.notify(error); }
    finally { this.setData({ busy: false }); }
  },
});
