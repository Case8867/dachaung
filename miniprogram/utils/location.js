const config = require('../config');
const api = require('./api');
const directory = require('./directory');
function get() { return wx.getStorageSync('serviceLocation') || { city: '北京市', source: config.mode === 'demo' ? 'demo' : 'manual', label: config.mode === 'demo' ? '北京市 · 示例城市' : '北京市 · 待定位 / 可切换' }; }
function save(value) { wx.setStorageSync('serviceLocation', value); return value; }
function chooseRegion(region) {
  const city = ['北京市', '上海市', '天津市', '重庆市'].includes(region[0]) ? region[0] : region[1];
  return save({ city, district: region[2], source: 'manual', label: city + (region[2] ? ' · ' + region[2] : '') });
}
async function locate() {
  const point = await new Promise((resolve, reject) => wx.getLocation({ type: 'gcj02', isHighAccuracy: true, success: resolve, fail: error => reject(new Error(/auth|deny|denied/i.test(error.errMsg || '') ? '定位未授权，请手动选城市，或在设置中允许定位' : '定位失败，请手动选择城市后继续')) }));
  if (config.mode === 'api') {
    const result = await api.reverseLocation({ latitude: point.latitude, longitude: point.longitude });
    if (!result || !result.city) throw new Error('未能识别城市，请手动选择');
    return save({ city: result.city, district: result.district || '', latitude: point.latitude, longitude: point.longitude, source: 'gps', label: result.city + ' · 当前位置' });
  }
  const nearest = directory.cities.map(c => ({ ...c, km: directory.distance(point, c) })).sort((a, b) => a.km - b.km)[0];
  if (nearest.km > 80) throw new Error('已获取定位；演示目录暂未覆盖此地，请手动选择城市');
  return save({ city: nearest.city, latitude: point.latitude, longitude: point.longitude, source: 'gps', label: nearest.city + ' · 当前位置（示例目录）' });
}
module.exports = { get, save, chooseRegion, locate };
