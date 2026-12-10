const TOKEN_KEY = 'ancheng_admin_token'
const ROLE_KEY = 'ancheng_admin_role'

// 统一 API 基地址：后端所有路由注册在 /api/v1 下。
// 页面只写业务路径（如 /admin/orders），前缀在此处拼接一次；
// 调用方若已带 /api/ 前缀则不重复添加，避免双前缀导致 404。
const API_BASE = (import.meta.env.VITE_API_BASE || '/api/v1').replace(/\/$/, '')

export class ApiError extends Error {
  status: number
  code?: number

  constructor(message: string, status: number, code?: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export function getCachedRole(): string {
  return localStorage.getItem(ROLE_KEY) || ''
}

export function setCachedRole(role: string): void {
  if (role) localStorage.setItem(ROLE_KEY, role)
  else localStorage.removeItem(ROLE_KEY)
}

export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(ROLE_KEY)
  window.dispatchEvent(new CustomEvent('admin:unauthorized'))
}

type Query = Record<string, string | number | boolean | undefined | null>

function withBase(path: string): string {
  if (path.startsWith('/api/')) return path
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`
}

function buildUrl(path: string, query?: Query): string {
  const fullPath = withBase(path)
  if (!query) return fullPath
  const search = new URLSearchParams()
  Object.entries(query).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    search.append(key, String(value))
  })
  const suffix = search.toString()
  return suffix ? `${fullPath}?${suffix}` : fullPath
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: Query
  anonymous?: boolean
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token && !options.anonymous) headers.Authorization = `Bearer ${token}`

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method || 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError('网络连接失败，请检查后端服务是否启动', 0)
  }

  const text = await response.text()
  let payload: { code?: number; message?: string; data?: unknown } = {}
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      throw new ApiError('服务返回内容无法解析', response.status)
    }
  }

  if (response.ok && payload.code === 0) {
    return payload.data as T
  }
  if (response.status === 401) {
    clearSession()
  }
  throw new ApiError(payload.message || `请求失败（${response.status}）`, response.status, payload.code)
}
