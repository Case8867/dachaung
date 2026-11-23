function appointment(value) {
  const raw = String(value || '');
  const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  return match ? { dateText: Number(match[2]) + '月' + Number(match[3]) + '日', fullDate: match[1] + '-' + match[2] + '-' + match[3], timeText: match[4] } : { dateText: raw, fullDate: raw, timeText: '' };
}
function order(item) { return { ...item, ...appointment(item.visitAt) }; }
module.exports = { appointment, order };
