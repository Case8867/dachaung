const options = [
  { id: 'outpatient_lobby', label: '门诊楼入口' },
  { id: 'main_entrance', label: '医院正门' },
  { id: 'custom', label: '其他地点' },
];
function validate(value) {
  if (!value || !options.some(item => item.id === value.type)) return '请选择见面地点';
  if (typeof value.detail !== 'string' || value.detail.trim().length > 120) return '地点说明请控制在 120 字以内';
  if (value.type === 'custom' && !value.detail.trim()) return '请填写具体见面地点';
  return '';
}
function summary(value) {
  if (!value) return '尚未约定';
  const selected = options.find(item => item.id === value.type);
  if (!selected) return '尚未约定';
  const detail = String(value.detail || '').trim();
  return value.type === 'custom' ? detail || '尚未约定' : selected.label + (detail ? ' · ' + detail : '');
}
module.exports = { options, validate, summary };
