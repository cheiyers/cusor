const TOKEN_KEY = 'bom_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setAuth(token, profile) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem('bom_profile', JSON.stringify(profile || {}))
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem('bom_profile')
}

export function getProfile() {
  try {
    return JSON.parse(localStorage.getItem('bom_profile') || '{}')
  } catch {
    return {}
  }
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) }
  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = headers['Content-Type'] || 'application/json'
  }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(`/api${path}`, { ...options, headers })
  if (!res.ok) {
    let detail = await res.text()
    try {
      const j = JSON.parse(detail)
      detail = j.detail?.message || j.detail || detail
      if (typeof detail === 'object') detail = JSON.stringify(detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail || res.statusText)
  }
  if (res.status === 204) return null
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('application/json')) return res.json()
  return res.blob()
}

function queryString(params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value === '' || value === null || value === undefined) return
    search.set(key, String(value))
  })
  return search.toString()
}

export const api = {
  login: async (username, password) => {
    const body = new URLSearchParams({
      username: String(username || '').trim(),
      password: String(password || ''),
    })
    let res
    try {
      res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body,
      })
    } catch {
      throw new Error('无法连接登录接口，请确认服务已在当前地址启动')
    }
    if (!res.ok) {
      let detail = '登录失败'
      try {
        const data = await res.json()
        if (typeof data.detail === 'string') detail = data.detail
      } catch {
        /* keep default */
      }
      throw new Error(detail)
    }
    return res.json()
  },
  materials: {
    list: async (q = '', limit = 100) => {
      const data = await request(`/materials?limit=${limit}&q=${encodeURIComponent(q || '')}`)
      return Array.isArray(data) ? data : (data.items || [])
    },
    page: (filters = {}, page = 1, pageSize = 20) =>
      request(`/materials?${queryString({ ...filters, page, page_size: pageSize })}`),
    create: (data) => request('/materials', { method: 'POST', body: JSON.stringify(data) }),
    batchUpdate: (data) => request('/materials/batch-update', { method: 'POST', body: JSON.stringify(data) }),
    update: (id, data) => request(`/materials/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id) => request(`/materials/${id}`, { method: 'DELETE' }),
  },
  params: {
    list: (filters = {}) => request(`/params?${queryString(filters)}`),
    get: (id) => request(`/params/${id}`),
    create: (data) => request('/params', { method: 'POST', body: JSON.stringify(data) }),
    update: (id, data) => request(`/params/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id) => request(`/params/${id}`, { method: 'DELETE' }),
  },
  boms: {
    list: async (q = '', limit = 50, includeLines = false) => {
      const data = await request(`/boms?limit=${limit}&include_lines=${includeLines}&q=${encodeURIComponent(q || '')}`)
      return Array.isArray(data) ? data : (data.items || [])
    },
    page: (filters = {}, page = 1, pageSize = 20) =>
      request(`/boms?${queryString({ ...(typeof filters === 'string' ? { q: filters } : filters), page, page_size: pageSize })}`),
    batchStatus: (data) => request('/boms/batch-status', { method: 'POST', body: JSON.stringify(data) }),
    get: (id) => request(`/boms/${id}`),
    tree: (id) => request(`/boms/${id}/tree`),
    byMaterial: (materialId) => request(`/boms/by-material/${materialId}`),
    create: (data) => request('/boms', { method: 'POST', body: JSON.stringify(data) }),
    update: (id, data) => request(`/boms/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id) => request(`/boms/${id}`, { method: 'DELETE' }),
    trial: (formula, params) => request('/boms/trial', { method: 'POST', body: JSON.stringify({ formula, params }) }),
  },
  master: {
    importXlsx: async (file, replace = true) => {
      const fd = new FormData()
      fd.append('file', file)
      return request(`/master/import-xlsx?replace=${replace}`, { method: 'POST', body: fd })
    },
  },
  customers: {
    list: () => request('/customers'),
    create: (data) => request('/customers', { method: 'POST', body: JSON.stringify(data) }),
  },
  templates: {
    list: () => request('/import-templates'),
    create: (data) => request('/import-templates', { method: 'POST', body: JSON.stringify(data) }),
  },
  exportTemplates: {
    list: (dataset = '') => request(`/export-templates${dataset ? `?dataset=${encodeURIComponent(dataset)}` : ''}`),
    fields: (dataset) => request(`/export-templates/fields?dataset=${encodeURIComponent(dataset)}`),
    create: (data) => request('/export-templates', { method: 'POST', body: JSON.stringify(data) }),
    update: (id, data) => request(`/export-templates/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    remove: (id) => request(`/export-templates/${id}`, { method: 'DELETE' }),
  },
  orders: {
    list: () => request('/orders'),
    lines: (filters = {}, page = 1, pageSize = 20) =>
      request(`/orders/lines?${queryString({ ...(typeof filters === 'string' ? { q: filters } : filters), page, page_size: pageSize })}`),
    batchConfirm: (data) => request('/orders/batch-confirm', { method: 'POST', body: JSON.stringify(data) }),
    batchDelete: (data) => request('/orders/batch-delete', { method: 'POST', body: JSON.stringify(data) }),
    fields: () => request('/orders/fields'),
    addField: (data) => request('/orders/fields', { method: 'POST', body: JSON.stringify(data) }),
    updateField: (id, data) => request(`/orders/fields/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    removeField: (id) => request(`/orders/fields/${id}`, { method: 'DELETE' }),
    get: (id) => request(`/orders/${id}`),
    create: (data) => request('/orders', { method: 'POST', body: JSON.stringify(data) }),
    confirm: (id, line_ids) =>
      request(`/orders/${id}/confirm`, { method: 'POST', body: JSON.stringify({ line_ids }) }),
    details: (id) => request(`/orders/${id}/details`),
    summary: (id, includeSemi = false) => request(`/orders/${id}/summary?include_semi=${includeSemi}`),
    importFile: async (file, mode = 'standard', templateId = null) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('mode', mode)
      if (templateId) fd.append('template_id', templateId)
      return request('/orders/import', { method: 'POST', body: fd })
    },
  },
}
