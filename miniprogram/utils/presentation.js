// 订单状态文案统一在这里映射：页面不再各自硬编码状态字符串。
const STATUS = {
  DRAFT: { label: '预约草稿', tone: 'neutral' },
  WAIT_PROVIDER: { label: '待接单', tone: 'warn' },
  WAIT_PAYMENT: { label: '待支付', tone: 'warn' },
  WAIT_SERVICE: { label: '待服务', tone: 'blue' },
  IN_SERVICE: { label: '服务中', tone: 'blue' },
  PENDING_CONFIRM: { label: '待确认完成', tone: 'warn' },
  COMPLETED: { label: '已完成', tone: 'neutral' },
  CANCELLED: { label: '已取消', tone: 'neutral' },
  AFTERSALE: { label: '售后处理中', tone: 'warn' },
};
const LEGACY = {
  pending: 'WAIT_PROVIDER',
  accepted: 'WAIT_PAYMENT',
  serving: 'IN_SERVICE',
  completed: 'COMPLETED',
  cancelled: 'CANCELLED',
};
const PAYMENT = {
  UNPAID: '待支付',
  PAYING: '支付处理中',
  PAID: '已支付',
  PAY_FAILED: '支付失败',
  REFUND_PENDING: '退款处理中',
  REFUNDED: '已退款',
  PARTIALLY_REFUNDED: '部分退款',
};
const REGISTRATION = {
  NOT_STARTED: '待协助挂号',
  PROCESSING: '挂号办理中',
  BOOKED: '已预约成功',
  NO_SLOT: '暂无号源',
  CHANGED: '已改期/换院',
};

function statusCode(value) { return LEGACY[value] || value || ''; }
function statusLabel(value) { const code = statusCode(value); return (STATUS[code] || {}).label || '状态未知'; }
function statusTone(value) { const code = statusCode(value); return (STATUS[code] || {}).tone || 'neutral'; }
function paymentLabel(value) { return PAYMENT[value] || value || ''; }
function registrationLabel(value) { return REGISTRATION[value] || value || ''; }
function amountText(cents) {
  if (cents === null || cents === undefined || cents === '') return '';
  return (Number(cents) / 100).toFixed(2);
}

function appointment(value) {
  const raw = String(value || '');
  const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  return match ? { dateText: Number(match[2]) + '月' + Number(match[3]) + '日', fullDate: match[1] + '-' + match[2] + '-' + match[3], timeText: match[4] } : { dateText: raw, fullDate: raw, timeText: '' };
}

function order(item) {
  const code = statusCode(item.status);
  return {
    ...item,
    statusCode: code,
    statusLabel: statusLabel(item.status),
    statusTone: statusTone(item.status),
    paymentLabel: paymentLabel(item.paymentStatus),
    registrationLabel: registrationLabel(item.registrationStatus),
    amountText: amountText(item.amountCents),
    payDeadlineText: item.payDeadlineAt ? String(item.payDeadlineAt).slice(11, 16) : '',
    ...appointment(item.visitAt),
  };
}

module.exports = {
  appointment,
  order,
  statusCode,
  statusLabel,
  statusTone,
  paymentLabel,
  registrationLabel,
  amountText,
  STATUS,
  PAYMENT,
  REGISTRATION,
};
