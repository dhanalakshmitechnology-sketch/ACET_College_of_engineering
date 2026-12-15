const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  const backendNode = res.headers.get('X-Backend-Node');
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  const data = await res.json();
  return { data, backendNode };
}

export const api = {
  getCatalog: () => request('/labs/catalog'),
  getLabs: () => request('/labs?limit=20'),
  launchLab: (payload) =>
    request('/labs/launch', { method: 'POST', body: JSON.stringify(payload) }),
  terminateLab: (sessionId) =>
    request(`/labs/${encodeURIComponent(sessionId)}/terminate`, { method: 'POST' }),
  submitExam: (payload) =>
    request('/exam/submit', { method: 'POST', body: JSON.stringify(payload) }),
  getExamSubmissions: () => request('/exam/submissions?limit=12'),
  getDashboardTelemetry: () => request('/dashboard/telemetry'),
  triggerWorkloadSpike: (payload) =>
    request('/workload/spike', { method: 'POST', body: JSON.stringify(payload) }),
};
