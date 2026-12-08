let csrfToken = '';
export function setCsrfToken(value) { csrfToken = value || ''; }

async function request(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const response = await fetch(path, {
    ...options,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(method !== 'GET' && csrfToken ? { 'X-CSRF-Token': csrfToken } : {}), ...(options.headers || {}) },
  });
  const contentType = response.headers.get('content-type') || '';
  const body = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof body === 'object' ? body?.detail?.message || body?.detail || body?.message : body;
    throw new Error(typeof message === 'string' ? message : `Request failed (${response.status})`);
  }
  return body;
}

export const api = {
  me: () => request('/api/v1/auth/me'),
  logout: () => request('/api/v1/auth/logout', { method: 'POST' }),
  health: () => request('/api/v1/health'),
  githubStatus: () => request('/api/v1/github/status'),
  agentStatus: () => request('/api/v1/agents/status'),
  issues: (query = 'limit=200') => request(`/api/v1/issues${query ? `?${query}` : ''}`),
  executions: (query = '') => request(`/api/v1/executions${query ? `?${query}` : ''}`),
  pullRequests: () => request('/api/v1/pull-requests'),
  repositories: (installationId) => request(`/api/v1/github/repositories?installation_id=${installationId}`),
  discoverIssues: () => request('/api/v1/issues/discover', { method: 'POST' }),
  selectRepository: (repoId, enabled) => request(`/api/v1/github/repositories/${repoId}/selection`, {
    method: 'PUT', body: JSON.stringify({ enabled }),
  }),
  startExecution: (issueId) => request('/api/v1/executions', {
    method: 'POST', body: JSON.stringify({ issue_id: issueId }),
  }),
  reviewPlan: (executionId, decision) => request(`/api/v1/executions/${executionId}/plan-review`, {
    method: 'POST', body: JSON.stringify(decision),
  }),
  reviewChanges: (executionId, decision) => request(`/api/v1/executions/${executionId}/changes-review`, {
    method: 'POST', body: JSON.stringify(decision),
  }),
  retryExecution: (executionId) => request(`/api/v1/executions/${executionId}/retry`, { method: 'POST' }),
  retryPullRequest: (executionId) => request(`/api/v1/executions/${executionId}/pull-request/retry`, { method: 'POST' }),
};
