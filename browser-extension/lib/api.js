/**
 * TimeTracker /api/v1 client for the browser extension.
 * Mirrors desktop/mobile: Bearer tt_… tokens, no session cookies.
 */

import { messages } from './messages.js';

export function normalizeServerUrl(value) {
  let url = String(value || '').trim();
  if (!url) return '';
  if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
  return url.replace(/\/+$/, '');
}

export function originFromServerUrl(serverUrl) {
  const normalized = normalizeServerUrl(serverUrl);
  if (!normalized) return null;
  try {
    return new URL(normalized).origin + '/*';
  } catch {
    return null;
  }
}

function isInfoPayload(data) {
  return data && typeof data === 'object' && data.api_version === 'v1' && typeof data.endpoints === 'object';
}

/** Build JSON API headers including optional Bearer token (for tests and request()). */
export function buildAuthHeaders(token, extra = {}) {
  const headers = {
    Accept: 'application/json',
    ...extra,
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

export function classifyError(error, response, data) {
  if (response) {
    const status = response.status;
    if (status === 401) {
      return { ok: false, code: 'UNAUTHORIZED', message: messages.authenticationFailed, status };
    }
    if (status === 403) {
      return {
        ok: false,
        code: data?.requires_2fa ? 'REQUIRES_2FA' : 'FORBIDDEN',
        message: data?.error || messages.accessDenied,
        status,
        data,
      };
    }
    if (status === 409) {
      return {
        ok: false,
        code: data?.error_code || 'CONFLICT',
        message: data?.error || data?.message || messages.conflict,
        status,
        data,
      };
    }
    if (status === 400) {
      return {
        ok: false,
        code: data?.error_code || 'VALIDATION',
        message: data?.error || data?.message || messages.requestFailed,
        status,
        data,
      };
    }
    if (status >= 500) {
      return { ok: false, code: 'SERVER_ERROR', message: messages.serverError, status };
    }
    return {
      ok: false,
      code: `HTTP_${status}`,
      message: data?.error || data?.message || messages.httpError(status),
      status,
      data,
    };
  }
  if (error?.name === 'AbortError') {
    return { ok: false, code: 'TIMEOUT', message: messages.timeout };
  }
  return {
    ok: false,
    code: 'NETWORK',
    message: messages.networkError,
  };
}

async function parseJsonSafe(response) {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export class ApiClient {
  constructor(baseUrl, token = null, options = {}) {
    this.baseUrl = normalizeServerUrl(baseUrl);
    this.token = token;
    this.timeoutMs = options.timeoutMs || 15000;
  }

  static normalizeBaseUrl(url) {
    return normalizeServerUrl(url);
  }

  async request(method, path, body = undefined) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    const headers = buildAuthHeaders(this.token, body !== undefined ? { 'Content-Type': 'application/json' } : {});

    try {
      const response = await fetch(`${this.baseUrl}${path}`, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });
      const data = await parseJsonSafe(response);
      if (!response.ok) {
        throw Object.assign(new Error('api_error'), { response, data });
      }
      return data;
    } catch (error) {
      if (error.response) {
        const classified = classifyError(error, error.response, error.data);
        const err = new Error(classified.message);
        Object.assign(err, classified);
        throw err;
      }
      const classified = classifyError(error);
      const err = new Error(classified.message);
      Object.assign(err, classified);
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  static async testPublicServerInfo(baseUrl) {
    const normalized = normalizeServerUrl(baseUrl);
    if (!normalized) return { ok: false, code: 'NO_URL', message: 'Please enter a server URL.' };
    try {
      const parsed = new URL(normalized);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        return { ok: false, code: 'BAD_URL', message: 'Server URL must start with http:// or https://.' };
      }
    } catch {
      return { ok: false, code: 'BAD_URL', message: 'Server URL is not valid.' };
    }

    const client = new ApiClient(normalized);
    try {
      const data = await client.request('GET', '/api/v1/info');
      if (!isInfoPayload(data)) {
        return {
          ok: false,
          code: 'NOT_TIMETRACKER',
          message: 'This address did not return a TimeTracker API response. Use the base URL only.',
        };
      }
      if (data.setup_required === true) {
        return {
          ok: false,
          code: 'SETUP_REQUIRED',
          message: 'TimeTracker is not fully set up yet. Finish setup in a browser first.',
        };
      }
      return { ok: true, app_version: data.app_version || null, timezone: data.timezone || null };
    } catch (error) {
      return {
        ok: false,
        code: error.code || 'NETWORK',
        message: error.message || 'Could not reach server.',
      };
    }
  }

  static async loginWithPassword(baseUrl, username, password) {
    const normalized = normalizeServerUrl(baseUrl);
    const client = new ApiClient(normalized);
    try {
      const data = await client.request('POST', '/api/v1/auth/login', { username, password });
      const token = data?.token;
      if (typeof token !== 'string' || !token.startsWith('tt_')) {
        return { ok: false, code: 'INVALID_RESPONSE', message: 'Login did not return a valid API token.' };
      }
      return { ok: true, token };
    } catch (error) {
      const data = error.data;
      if (error.status === 403 && data?.requires_2fa && data?.temp_token) {
        return {
          ok: false,
          code: 'REQUIRES_2FA',
          requires_2fa: true,
          temp_token: String(data.temp_token),
          message: data.error || 'Two-factor authentication required.',
        };
      }
      return {
        ok: false,
        code: error.code || 'NETWORK',
        message: error.message || 'Login failed.',
        status: error.status,
      };
    }
  }

  static async verifyLogin2fa(baseUrl, tempToken, code) {
    const normalized = normalizeServerUrl(baseUrl);
    const client = new ApiClient(normalized);
    try {
      const data = await client.request('POST', '/api/v1/auth/2fa/verify', {
        temp_token: tempToken,
        code,
      });
      const token = data?.token;
      if (typeof token !== 'string' || !token.startsWith('tt_')) {
        return { ok: false, code: 'INVALID_RESPONSE', message: 'Verification did not return a valid API token.' };
      }
      return { ok: true, token };
    } catch (error) {
      const msg = error.data?.error || error.message || 'Verification failed.';
      return { ok: false, code: error.code || 'UNAUTHORIZED', message: msg };
    }
  }

  async validateSession() {
    try {
      const data = await this.request('GET', '/api/v1/users/me');
      if (data?.user) return { ok: true, user: data.user };
      return { ok: false, code: 'INVALID_RESPONSE', message: 'Server returned an invalid user payload.' };
    } catch (error) {
      if (error.status === 403) {
        try {
          await this.request('GET', '/api/v1/timer/status');
          return { ok: true };
        } catch (fallbackError) {
          return {
            ok: false,
            code: fallbackError.code || 'FORBIDDEN',
            message: fallbackError.message || 'Access denied.',
          };
        }
      }
      return {
        ok: false,
        code: error.code || 'NETWORK',
        message: error.message || 'Session validation failed.',
        status: error.status,
      };
    }
  }

  getTimerStatus() {
    return this.request('GET', '/api/v1/timer/status');
  }

  startTimer({ projectId = null, clientId = null, taskId = null, notes = '' }) {
    const body = {};
    if (projectId) body.project_id = projectId;
    if (clientId) body.client_id = clientId;
    if (taskId) body.task_id = taskId;
    if (notes) body.notes = notes;
    return this.request('POST', '/api/v1/timer/start', body);
  }

  pauseTimer() {
    return this.request('POST', '/api/v1/timer/pause');
  }

  resumeTimer() {
    return this.request('POST', '/api/v1/timer/resume');
  }

  stopTimer({ stopTime = null } = {}) {
    const body = {};
    if (stopTime) body.stop_time = stopTime;
    return this.request('POST', '/api/v1/timer/stop', Object.keys(body).length ? body : undefined);
  }

  sendHeartbeat() {
    return this.request('POST', '/api/v1/timer/heartbeat');
  }

  /**
   * Answer the "Still working?" idle prompt (Issue #722).
   * answer: "yes" | "stop" | "trim"; notifiedAt = the idle check token the
   * extension was shown, so the server can apply first-answer-wins across
   * devices (stale answers return { already_resolved: true }).
   */
  idleResponse(answer, notifiedAt = null) {
    const body = { answer };
    if (notifiedAt) body.notified_at = notifiedAt;
    return this.request('POST', '/api/v1/timer/idle-response', body);
  }

  getProjects(params = {}) {
    const qs = new URLSearchParams();
    if (params.status) qs.set('status', params.status);
    if (params.client_id) qs.set('client_id', String(params.client_id));
    if (params.page) qs.set('page', String(params.page));
    if (params.per_page) qs.set('per_page', String(params.per_page));
    const q = qs.toString();
    return this.request('GET', `/api/v1/projects${q ? `?${q}` : ''}`);
  }

  /** Fetch every page of projects matching the given filters. */
  async getAllProjects(params = {}) {
    const perPage = params.per_page || 100;
    let page = 1;
    const byId = new Map();
    while (true) {
      const resp = await this.getProjects({ ...params, per_page: perPage, page });
      for (const p of resp?.projects || []) {
        if (p && p.id != null && !byId.has(p.id)) {
          byId.set(p.id, p);
        }
      }
      const pages = resp?.pagination?.pages ?? 1;
      if (page >= pages) break;
      page += 1;
    }
    return { projects: Array.from(byId.values()) };
  }

  createProject({ name, clientId = null, description }) {
    const body = { name };
    if (clientId) body.client_id = clientId;
    if (description) body.description = description;
    return this.request('POST', '/api/v1/projects', body);
  }

  getTasks(params = {}) {
    const qs = new URLSearchParams();
    if (params.project_id) qs.set('project_id', String(params.project_id));
    if (params.status) qs.set('status', params.status);
    if (params.page) qs.set('page', String(params.page));
    if (params.per_page) qs.set('per_page', String(params.per_page));
    const q = qs.toString();
    return this.request('GET', `/api/v1/tasks${q ? `?${q}` : ''}`);
  }

  /** Fetch open tasks across projects (capped at 3 pages = 300 tasks for fast search). */
  async getAllTasks(params = {}) {
    const perPage = params.per_page || 100;
    const maxPages = params.maxPages || 3;
    let page = 1;
    const byId = new Map();
    while (page <= maxPages) {
      const resp = await this.getTasks({ ...params, per_page: perPage, page });
      for (const t of resp?.tasks || []) {
        if (t && t.id != null && !byId.has(t.id)) {
          byId.set(t.id, t);
        }
      }
      const pages = resp?.pagination?.pages ?? 1;
      if (page >= pages) break;
      page += 1;
    }
    return { tasks: Array.from(byId.values()) };
  }

  createTask({ name, projectId, description }) {
    const body = { name, project_id: projectId };
    if (description) body.description = description;
    return this.request('POST', '/api/v1/tasks', body);
  }

  getClients(params = {}) {
    const qs = new URLSearchParams();
    if (params.page) qs.set('page', String(params.page));
    if (params.per_page) qs.set('per_page', String(params.per_page));
    const q = qs.toString();
    return this.request('GET', `/api/v1/clients${q ? `?${q}` : ''}`);
  }

  createClient({ name, email, company }) {
    const body = { name };
    if (email) body.email = email;
    if (company) body.company = company;
    return this.request('POST', '/api/v1/clients', body);
  }

  getFavoriteProjects() {
    return this.request('GET', '/api/v1/users/me/favorites/projects');
  }

  addFavoriteProject(projectId) {
    return this.request('POST', '/api/v1/users/me/favorites/projects', {
      project_id: Number(projectId),
    });
  }

  removeFavoriteProject(projectId) {
    return this.request('DELETE', `/api/v1/users/me/favorites/projects/${Number(projectId)}`);
  }

  getUsersMe() {
    return this.request('GET', '/api/v1/users/me');
  }

  /**
   * Summary report (total/billable hours, entries, per-project totals).
   * startDate/endDate: local 'YYYY-MM-DD'.
   */
  getSummary({ startDate = null, endDate = null } = {}) {
    const qs = new URLSearchParams();
    if (startDate) qs.set('start_date', startDate);
    if (endDate) qs.set('end_date', endDate);
    const q = qs.toString();
    return this.request('GET', `/api/v1/reports/summary${q ? `?${q}` : ''}`);
  }

  /**
   * Time entries for a date range (used by the Recents and Insights tabs).
   * Entries carry project/client/task display names.
   */
  getTimeEntries(params = {}) {
    const qs = new URLSearchParams();
    if (params.startDate) qs.set('start_date', params.startDate);
    if (params.endDate) qs.set('end_date', params.endDate);
    if (params.projectId) qs.set('project_id', String(params.projectId));
    if (params.billable === true || params.billable === false) {
      qs.set('billable', params.billable ? 'true' : 'false');
    }
    if (params.includeActive) qs.set('include_active', 'true');
    if (params.page) qs.set('page', String(params.page));
    if (params.perPage) qs.set('per_page', String(params.perPage));
    const q = qs.toString();
    return this.request('GET', `/api/v1/time-entries${q ? `?${q}` : ''}`);
  }

  /** Weekly time goals for the authenticated user (read:users scope). */
  getWeeklyGoals(params = {}) {
    const qs = new URLSearchParams();
    if (params.status) qs.set('status', params.status);
    const q = qs.toString();
    return this.request('GET', `/api/v1/weekly-goals${q ? `?${q}` : ''}`);
  }

  /** Create a manual time entry. */
  createTimeEntry({
    projectId = null,
    clientId = null,
    taskId = null,
    startTime = null,
    endTime = null,
    durationSeconds = null,
    notes = '',
    tags = '',
    billable = true,
  }) {
    const body = { billable: Boolean(billable), source: 'manual' };
    if (projectId) body.project_id = Number(projectId);
    if (clientId && !projectId) body.client_id = Number(clientId);
    if (taskId) body.task_id = Number(taskId);
    if (startTime) body.start_time = startTime;
    if (endTime) body.end_time = endTime;
    if (durationSeconds != null) body.duration_seconds = Math.round(Number(durationSeconds));
    if (notes) body.notes = notes;
    if (tags) body.tags = tags;
    return this.request('POST', '/api/v1/time-entries', body);
  }

  /** Partial update — used for quick notes, billable, tags, task, or start time. */
  updateTimeEntry(entryId, fields) {
    return this.request('PATCH', `/api/v1/time-entries/${Number(entryId)}`, fields);
  }

  /** Delete a time entry (discard accidental timer or remove recent entry). */
  deleteTimeEntry(entryId) {
    return this.request('DELETE', `/api/v1/time-entries/${Number(entryId)}`);
  }
}

/** Elapsed work seconds from a timer payload (respects break_seconds and paused_at). */
export function elapsedSecondsFromTimer(timer, now = Date.now()) {
  // Prefer the unambiguous UTC mirror (start_time_utc, ISO with Z) when the
  // server provides it — naive start_time values would be parsed in the
  // device timezone and skew elapsed by the timezone difference.
  if (!timer?.start_time && !timer?.start_time_utc) return 0;
  const start = Date.parse(timer.start_time_utc ?? timer.start_time);
  if (Number.isNaN(start)) return 0;
  const pausedRaw = timer.paused_at_utc ?? timer.paused_at;
  const endRef = pausedRaw ? Date.parse(pausedRaw) : now;
  if (Number.isNaN(endRef)) return 0;
  const breakSec = Number(timer.break_seconds) || 0;
  return Math.max(0, Math.floor((endRef - start) / 1000) - breakSec);
}

/** Format as HHh:MMm (issue #700). */
export function formatElapsedHhMm(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds || 0));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  return messages.elapsed(String(hours).padStart(2, '0'), String(minutes).padStart(2, '0'));
}

/** Compact badge text, e.g. "1:23" or "12h". */
export function formatBadgeText(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds || 0));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  if (hours >= 10) return `${hours}h`;
  if (hours > 0) return `${hours}:${String(minutes).padStart(2, '0')}`;
  return `:${String(minutes).padStart(2, '0')}`;
}
