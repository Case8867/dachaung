import { request } from './client'

export interface Me {
  id: string
  name: string
  role: string
  staffRole: string
}

export interface LoginResult {
  token: string
  role: string
  user: { id: string; name: string }
}

export interface OrderSummary {
  id: string
  patientName: string
  hospital: string
  department: string
  visitAt: string
  createdAt: string
  status: string
  paymentStatus: string
  amountCents: number
  upgradeAmountCents: number
  settlementStatus: string
  guideName: string
  lateStage: number
  cancelStage: string
  refundCents: number
}

export interface Paged<T> {
  items: T[]
  total?: number
  limit: number
  offset: number
}

export interface OrderDetail extends OrderSummary {
  ownerId: string
  city: string
  registrationStatus: string
  expectedMeetTime: string | null
  acceptAt: string | null
  paidAt: string | null
  completedAt: string | null
  events: Array<{ id: string; title: string; type: string; source: string; at: string; by: string; abnormalReason: string }>
  assignments: Array<{ id: string; providerId: string; type: string; status: string; acceptedAt: string; releasedAt: string | null; changeReason: string }>
  payments: Array<{ id: string; type: string; amountCents: number; status: string; paidAt: string | null }>
  refunds: Array<{
    id: string
    paymentId: string
    amountCents: number
    reason: string
    status: string
    failureReason?: string
    createdAt: string
  }>
  complaints: Array<{ id: string; type: string; status: string; description: string; createdAt: string }>
  replacementRequests: Array<{ id: string; fromProviderId: string; toProviderId: string; status: string; reason: string; createdAt: string }>
}

export interface Provider {
  id: string
  userId: string
  name: string
  phone: string
  city: string
  area: string
  experience: string
  reviewStatus: string
  serviceStatus: string
  hospitalIds: string[]
  orderCount: number
  completedCount: number
}

export interface ProviderDetail extends Provider {
  credentials: Array<{ id: string; credentialType: string; credentialNo: string; expiresAt: string | null; status: string; note: string }>
  trainings: Array<{ id: string; course: string; examResult: string; completedAt: string | null }>
  violations: Array<{ id: string; orderId: string; violationType: string; description: string; penalty: string; createdAt: string }>
}

export interface City {
  id: string
  name: string
  aliases: string[]
  latitude: number
  longitude: number
  districts: string[]
  status: string
}

export interface Hospital {
  id: string
  name: string
  city: string
  address: string
  notice: string
  status: string
  lastVerifiedAt: string | null
  branchCount: number
}

export interface Branch {
  id: string
  hospitalId: string
  name: string
  address: string
  city: string
  district: string
  latitude: number | null
  longitude: number | null
  serviceStatus: string
  lastVerifiedAt: string | null
  departments: Array<{ id: string; name: string }>
  channels: Array<{ id: string; type: string; officialUrl: string; instructions: string }>
}

export interface HospitalDetail extends Hospital {
  branches: Branch[]
}

export interface PackageVersion {
  id: string
  version: number
  priceCents: number
  status: string
  effectiveFrom: string
  effectiveTo: string | null
  content: string[]
}

export interface ServicePackage {
  id: string
  code: string
  name: string
  status: string
  versions: PackageVersion[]
}

export interface CommissionRule {
  id: string
  rateBp: number
  rateText: string
  status: string
  effectiveFrom: string
  effectiveTo: string | null
}

export interface Complaint {
  id: string
  orderId: string
  applicantId: string
  complaintType: string
  description: string
  status: string
  result: string
  createdAt: string
}

export interface Payment {
  id: string
  orderId: string
  payerUserId: string
  paymentType: string
  amountCents: number
  status: string
  channel: string
  merchantTradeNo: string
  paidAt: string | null
  createdAt: string
}

export interface Refund {
  id: string
  orderId: string
  paymentId: string
  amountCents: number
  reason: string
  status: string
  channelRefundNo: string
  createdAt: string
}

export interface Settlement {
  id: string
  orderId: string
  providerId: string
  grossCents: number
  commissionCents: number
  netCents: number
  status: string
  payoutStatus: string
  payoutRef: string
  payoutChannel: string
  paidOutAt: string | null
  initiatedAt: string
}

export interface StaffMember {
  id: string
  name: string
  maskedPhone: string
  staffRole: string
  role: string
  createdAt: string
}

export interface AuditLog {
  id: string
  actorId: string
  actorRole: string
  action: string
  resourceType: string
  resourceId: string
  purpose: string
  result: string
  createdAt: string
}

export interface Dashboard {
  todayOrders: number
  waitProvider: number
  waitPayment: number
  waitService: number
  inService: number
  pendingConfirm: number
  afterSale: number
  pendingComplaints: number
  pendingProviders: number
  pendingRefunds: number
}

export interface AftersaleOrder {
  id: string
  patientName: string
  hospital: string
  department: string
  visitAt: string | null
  source: string
  preStatus: string
  paymentStatus: string
  settlementStatus: string
  refundCents: number
  cancelStage: string
  hasPendingComplaint: boolean
  updatedAt: string | null
}

export interface Recovery {
  id: string
  settlementId: string
  refundId: string
  orderId: string
  providerId: string
  amountCents: number
  status: string
  recoveredAt: string | null
  note: string
  createdAt: string
}

export const adminApi = {
  login: (phone: string, password: string) =>
    request<LoginResult>('/auth/login', {
      method: 'POST',
      anonymous: true,
      body: { phone, role: 'user', method: 'password', password },
    }),
  me: () => request<Me>('/me'),

  dashboard: () => request<Dashboard>('/admin/dashboard'),
  orders: (query: Record<string, string | number>) =>
    request<Paged<OrderSummary>>('/admin/orders', { query }),
  orderDetail: (id: string) => request<OrderDetail>(`/admin/orders/${encodeURIComponent(id)}`),
  lateOrders: (limit = 50) =>
    request<OrderSummary[]>('/admin/after-sales/late-orders', { query: { limit } }),
  rematches: (limit = 50) =>
    request<OrderSummary[]>('/admin/after-sales/rematches', { query: { limit } }),
  proposeReplacement: (orderId: string, body: { toProviderId: string; reason: string }) =>
    request(`/admin/orders/${encodeURIComponent(orderId)}/replacement-requests`, {
      method: 'POST',
      body,
    }),
  replacements: (orderId: string) =>
    request<Array<{ id: string; toProviderId: string; status: string; reason: string; createdAt: string }>>(
      `/admin/orders/${encodeURIComponent(orderId)}/replacement-requests`,
    ),

  providers: (query: Record<string, string | number>) => request<Provider[]>('/admin/providers', { query }),
  provider: (id: string) => request<ProviderDetail>(`/admin/providers/${encodeURIComponent(id)}`),
  reviewProvider: (id: string, body: Record<string, unknown>) =>
    request(`/admin/providers/${encodeURIComponent(id)}/review`, { method: 'POST', body }),
  updateProvider: (id: string, body: Record<string, unknown>) =>
    request(`/admin/providers/${encodeURIComponent(id)}`, { method: 'PATCH', body }),
  addCredential: (id: string, body: Record<string, unknown>) =>
    request(`/admin/providers/${encodeURIComponent(id)}/credentials`, { method: 'POST', body }),
  reviewCredential: (id: string, body: Record<string, unknown>) =>
    request(`/admin/credentials/${encodeURIComponent(id)}/review`, { method: 'POST', body }),
  addTraining: (id: string, body: Record<string, unknown>) =>
    request(`/admin/providers/${encodeURIComponent(id)}/trainings`, { method: 'POST', body }),
  addViolation: (id: string, body: Record<string, unknown>) =>
    request(`/admin/providers/${encodeURIComponent(id)}/violations`, { method: 'POST', body }),

  cities: () => request<City[]>('/admin/cities'),
  createCity: (body: Record<string, unknown>) => request('/admin/cities', { method: 'POST', body }),
  updateCity: (id: string, body: Record<string, unknown>) =>
    request(`/admin/cities/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  hospitals: (city = '') => request<Hospital[]>('/admin/hospitals', { query: { city } }),
  hospital: (id: string) => request<HospitalDetail>(`/admin/hospitals/${encodeURIComponent(id)}`),
  createHospital: (body: Record<string, unknown>) => request('/admin/hospitals', { method: 'POST', body }),
  updateHospital: (id: string, body: Record<string, unknown>) =>
    request(`/admin/hospitals/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  createBranch: (hospitalId: string, body: Record<string, unknown>) =>
    request(`/admin/hospitals/${encodeURIComponent(hospitalId)}/branches`, { method: 'POST', body }),
  updateBranch: (id: string, body: Record<string, unknown>) =>
    request(`/admin/branches/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  addDepartment: (branchId: string, body: Record<string, unknown>) =>
    request(`/admin/branches/${encodeURIComponent(branchId)}/departments`, { method: 'POST', body }),
  deleteDepartment: (id: string) =>
    request(`/admin/departments/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  addChannel: (branchId: string, body: Record<string, unknown>) =>
    request(`/admin/branches/${encodeURIComponent(branchId)}/booking-channels`, { method: 'POST', body }),
  deleteChannel: (id: string) =>
    request(`/admin/booking-channels/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  packages: () => request<ServicePackage[]>('/admin/packages'),
  createVersion: (packageId: string, body: Record<string, unknown>) =>
    request(`/admin/packages/${encodeURIComponent(packageId)}/versions`, { method: 'POST', body }),
  commissionRules: () => request<CommissionRule[]>('/admin/commission-rules'),
  createCommissionRule: (body: Record<string, unknown>) =>
    request('/admin/commission-rules', { method: 'POST', body }),

  complaints: (query: Record<string, string | number>) => request<Complaint[]>('/admin/complaints', { query }),
  resolveComplaint: (id: string, body: Record<string, unknown>) =>
    request(`/admin/complaints/${encodeURIComponent(id)}/resolve`, { method: 'POST', body }),
  refund: (orderId: string, body: { amountCents: number; reason: string }) =>
    request(`/admin/orders/${encodeURIComponent(orderId)}/refunds`, { method: 'POST', body }),
  aftersaleOrders: (limit = 50) =>
    request<AftersaleOrder[]>('/admin/after-sales/aftersale-orders', { query: { limit } }),
  resolveAftersale: (orderId: string, body: Record<string, unknown>) =>
    request(`/admin/orders/${encodeURIComponent(orderId)}/aftersale/resolve`, {
      method: 'POST',
      body,
    }),
  recoveries: (query: Record<string, string | number> = {}) =>
    request<Recovery[]>('/admin/recoveries', { query }),
  recoverItem: (id: string, body: Record<string, unknown>) =>
    request(`/admin/recoveries/${encodeURIComponent(id)}/recover`, { method: 'POST', body }),

  payments: (query: Record<string, string | number>) => request<Paged<Payment>>('/admin/payments', { query }),
  refunds: (query: Record<string, string | number>) => request<Paged<Refund>>('/admin/refunds', { query }),
  settlements: (query: Record<string, string | number>) =>
    request<Settlement[]>('/admin/settlements', { query }),
  settlementStatus: (id: string, status: string) =>
    request(`/admin/settlements/${encodeURIComponent(id)}/status`, { method: 'POST', body: { status } }),
  settlementPayout: (id: string, body: Record<string, unknown>) =>
    request(`/admin/settlements/${encodeURIComponent(id)}/payout`, { method: 'POST', body }),

  staff: (keyword = '') => request<StaffMember[]>('/admin/staff', { query: { keyword } }),
  staffRole: (userId: string, body: Record<string, unknown>) =>
    request(`/admin/staff/${encodeURIComponent(userId)}/role`, { method: 'POST', body }),
  auditLogs: (limit = 100) => request<AuditLog[]>('/admin/audit-logs', { query: { limit } }),
  systemInfo: () => request<Record<string, unknown>>('/admin/system-info'),
}
