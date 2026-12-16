/**
 * Thin REST API client with cookie credentials and structured error handling.
 */

export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function request(path, options = {}) {
  const { body, headers = {}, isFormData = false, ...rest } = options;
  const fetchHeaders = { 'X-Requested-With': 'fetch', ...headers };
  let fetchBody = body;

  if (body !== undefined && !isFormData) {
    fetchHeaders['Content-Type'] = 'application/json';
    fetchBody = JSON.stringify(body);
  }

  const resp = await fetch(path, {
    credentials: 'same-origin',
    headers: fetchHeaders,
    body: fetchBody,
    ...rest,
  });

  let data = null;
  const contentType = resp.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    data = await resp.json();
  }

  if (!resp.ok) {
    const msg = (data && (data.detail || data.message)) || `Erro HTTP ${resp.status}`;
    throw new ApiError(msg, resp.status, data);
  }
  return data;
}

export const api = {
  // Auth
  getAuthConfig: () => request('/api/auth/config'),
  loginGoogle: (credential) => request('/api/auth/google', { method: 'POST', body: { credential } }),
  loginDev: (email, name) => request('/api/auth/dev-login', { method: 'POST', body: { email, name } }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),

  // Personal Workspace Settings
  getWorkspace: () => request('/api/workspace'),
  updateWorkspace: (payload) => request('/api/workspace', { method: 'PATCH', body: payload }),

  // Materialized Analytics (read-only from NoSQL analytics collection)
  getAnalyticsBundle: () => request('/api/analytics/bundle'),
  recomputeAnalytics: () => request('/api/analytics/recompute', { method: 'POST' }),

  // Accounts
  listAccounts: (includeInactive = true) =>
    request(`/api/accounts?include_inactive=${includeInactive}`),
  createAccount: (payload) => request('/api/accounts', { method: 'POST', body: payload }),
  updateAccount: (id, payload) =>
    request(`/api/accounts/${encodeURIComponent(id)}`, { method: 'PATCH', body: payload }),
  deleteAccount: (id) =>
    request(`/api/accounts/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  // Monthly Snapshots
  listSnapshots: () => request('/api/snapshots'),
  getSnapshot: (month) => request(`/api/snapshots/${encodeURIComponent(month)}`),
  upsertSnapshot: (month, payload) =>
    request(`/api/snapshots/${encodeURIComponent(month)}`, { method: 'PUT', body: payload }),
  patchSingleBalance: (month, accountId, value) =>
    request(`/api/snapshots/${encodeURIComponent(month)}/entry`, {
      method: 'PATCH',
      body: { account_id: accountId, value },
    }),
  deleteSnapshot: (month) =>
    request(`/api/snapshots/${encodeURIComponent(month)}`, { method: 'DELETE' }),

  // Yearly Records (independent Annual Entries)
  listYearlyRecords: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set('search', params.search);
    if (params.year_from) qs.set('year_from', String(params.year_from));
    if (params.year_to) qs.set('year_to', String(params.year_to));
    const q = qs.toString();
    return request(`/api/yearly${q ? '?' + q : ''}`);
  },
  upsertYearlyRecord: (year, payload) =>
    request(`/api/yearly/${year}`, { method: 'PUT', body: payload }),
  deleteYearlyRecord: (year) =>
    request(`/api/yearly/${year}`, { method: 'DELETE' }),

  // Import / Export
  importXlsx: (file, replaceExisting = false) => {
    const fd = new FormData();
    fd.append('file', file);
    return request(`/api/data/import/xlsx?replace_existing=${replaceExisting}`, {
      method: 'POST',
      body: fd,
      isFormData: true,
    });
  },
};
