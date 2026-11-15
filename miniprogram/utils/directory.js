// Hospitals are sample directory entries; all people and availability are synthetic.
const cities = [
  { city: '北京市', latitude: 39.9042, longitude: 116.4074, hospitals: ['北京协和医院', '北京大学人民医院', '首都医科大学附属北京朝阳医院'] },
  { city: '上海市', latitude: 31.2304, longitude: 121.4737, hospitals: ['复旦大学附属中山医院', '上海交通大学医学院附属瑞金医院', '上海市第六人民医院'] },
  { city: '广州市', latitude: 23.1291, longitude: 113.2644, hospitals: ['中山大学附属第一医院', '广东省人民医院', '广州医科大学附属第一医院'] },
];
const departments = ['心内科', '内分泌科', '骨科', '神经内科', '消化内科', '全科医学科'];
const hospitals = cities.flatMap((city, c) => city.hospitals.map((name, h) => ({ id: 'hospital-' + c + '-' + h, name, city: city.city, address: city.city + ' · 演示院区', departments, demo: true })));
const doctors = hospitals.flatMap(h => departments.map((department, i) => ({ id: h.id + '-doctor-' + i, name: ['陈医生（示例）', '李医生（示例）', '张医生（示例）'][i % 3], title: '示例专科医生', hospitalId: h.id, department, demo: true })));
const guides = cities.flatMap((city, c) => [0, 1].map((i) => ({ id: c === 0 && i === 0 ? 'guide-demo' : 'guide-' + c + '-' + i, name: i ? '李老师（示例）' : '周师傅（示例）', city: city.city, area: city.city, experience: i ? '2 年服务经验' : '3 年服务经验', rating: '4.9', services: ['陪同挂号', '候诊陪同', '检查引导'], hospitalIds: hospitals.filter(h => h.city === city.city).map(h => h.id), reviewStatus: 'approved', demo: true })));
function sameCity(a, b) { return String(a || '').replace(/市$/, '') === String(b || '').replace(/市$/, ''); }
function distance(a, b) {
  const rad = n => n * Math.PI / 180;
  const dlat = rad(b.latitude - a.latitude), dlng = rad(b.longitude - a.longitude);
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(Math.sin(dlat / 2) ** 2 + Math.cos(rad(a.latitude)) * Math.cos(rad(b.latitude)) * Math.sin(dlng / 2) ** 2)));
}
module.exports = { cities, hospitals, doctors, guides, departments, sameCity, distance };
