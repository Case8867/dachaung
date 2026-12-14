const store = require('../../utils/store');
const location = require('../../utils/location');
const ui = require('../../utils/ui');
Page({
  data: { tab: 'hospitals', hospitals: [], guides: [], doctors: [], selected: null, loading: true, doctorLoading: false, error: '', doctorError: '', demo: ui.demo, cityLabel: '', departmentFilter: '', doctorDepartments: [], visibleDoctors: [] },
  onLoad(options) { this.setData({ tab: options.tab === 'guides' ? 'guides' : 'hospitals' }); },
  onShow() {
    this.refresh();
    const picked = wx.getStorageSync('mapSelectedHospital');
    if (picked && picked.id) {
      wx.removeStorageSync('mapSelectedHospital');
      const query = [
        'hospitalId=' + encodeURIComponent(picked.hospitalId || picked.id),
        'branchId=' + encodeURIComponent(picked.branchId || ''),
        'branchName=' + encodeURIComponent(picked.branchName || ''),
      ].join('&');
      ui.open('/pages/form/index?' + query);
    }
  },
  openMap() { ui.open('/pages/hospital-map/index'); },
  async refresh() {
    const area = location.get(), generation = (this.generation || 0) + 1; this.generation = generation;
    this.setData({ loading: true, error: '', cityLabel: area.label, selected: null, doctors: [], visibleDoctors: [], departmentFilter: '', notice: '' });
    try {
      const [hospitals, guides] = await Promise.all([store.listHospitals(area), store.listGuides(area)]);
      if (this.generation === generation && area.city === location.get().city) this.setData({ hospitals, guides, notice: (hospitals.find(h => h.notice) || {}).notice || '' });
    } catch (error) { if (this.generation === generation) this.setData({ error: error.message }); }
    finally { if (this.generation === generation) this.setData({ loading: false }); }
  },
  switchTab(e) { this.setData({ tab: e.currentTarget.dataset.tab }); },
  changeCity() { ui.open('/pages/location/index'); },
  closeHospital() { this.doctorRequest = (this.doctorRequest || 0) + 1; this.setData({ selected: null, doctors: [], visibleDoctors: [] }); },
  department(e) { const departmentFilter = e.currentTarget.dataset.name; this.setData({ departmentFilter, visibleDoctors: departmentFilter ? this.data.doctors.filter(doctor => doctor.department === departmentFilter) : this.data.doctors }); },
  async hospital(e) {
    const selected = this.data.hospitals.find(h => h.id === e.currentTarget.dataset.id); if (!selected) return;
    const generation = this.generation, request = (this.doctorRequest || 0) + 1; this.doctorRequest = request;
    const current = () => this.generation === generation && this.doctorRequest === request && this.data.selected && this.data.selected.id === selected.id;
    this.setData({ selected, doctors: [], visibleDoctors: [], departmentFilter: '', doctorDepartments: [], doctorLoading: true, doctorError: '' });
    try { const doctors = await store.listDoctors(selected.id); if (current()) this.setData({ doctors, visibleDoctors: doctors, doctorDepartments: Array.from(new Set([...(selected.departments || []), ...doctors.map(doctor => doctor.department)])) }); }
    catch (error) { if (current()) this.setData({ doctorError: error.message }); }
    finally { if (current()) this.setData({ doctorLoading: false }); }
  },
  reserve(e) { const d = e.currentTarget.dataset; const query = Object.keys(d).filter(k => ['hospitalId', 'doctorId', 'guideId'].includes(k)).map(k => k + '=' + encodeURIComponent(d[k])).join('&'); ui.open('/pages/form/index?' + query); },
});
