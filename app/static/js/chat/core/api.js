/**
 * Session REST client for Team Chat (/api/chat/*).
 */

export function getCsrfToken() {
  return (
    document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') ||
    document.querySelector('input[name="csrf_token"]')?.value ||
    ''
  );
}

export class ChatApi {
  constructor({ quiet = false } = {}) {
    this.quiet = quiet;
  }

  async request(method, path, options = {}) {
    const { body, formData, headers = {}, raw = false } = options;
    const reqHeaders = { 'X-Requested-With': 'XMLHttpRequest', ...headers };

    let payload;
    if (formData) {
      if (!formData.has('csrf_token')) {
        formData.append('csrf_token', getCsrfToken());
      }
      payload = formData;
    } else if (body !== undefined && body !== null) {
      reqHeaders['Content-Type'] = 'application/json';
      reqHeaders['X-CSRFToken'] = getCsrfToken();
      payload = JSON.stringify(body);
    } else if (method !== 'GET' && method !== 'HEAD') {
      reqHeaders['X-CSRFToken'] = getCsrfToken();
    }

    const res = await fetch(path, {
      method,
      headers: reqHeaders,
      body: payload,
      credentials: 'same-origin',
      __ttQuiet: this.quiet,
    });

    if (raw) return res;

    let data = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      try {
        data = await res.json();
      } catch (_) {
        data = null;
      }
    }

    if (!res.ok) {
      const err = new Error((data && (data.error || data.message)) || `HTTP ${res.status}`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  // Channels
  listChannels() {
    return this.request('GET', '/api/chat/channels');
  }

  listSidebar() {
    return this.request('GET', '/api/chat/sidebar').catch((e) => {
      if (e.status === 404) return this.listChannels();
      throw e;
    });
  }

  browseChannels() {
    return this.request('GET', '/api/chat/channels/browse');
  }

  createChannel(payload) {
    return this.request('POST', '/api/chat/channels', { body: payload });
  }

  getChannel(channelId) {
    return this.request('GET', `/api/chat/channels/${channelId}`);
  }

  updateChannel(channelId, payload) {
    return this.request('PATCH', `/api/chat/channels/${channelId}`, { body: payload });
  }

  joinChannel(channelId) {
    return this.request('POST', `/api/chat/channels/${channelId}/join`);
  }

  leaveChannel(channelId) {
    return this.request('POST', `/api/chat/channels/${channelId}/leave`);
  }

  archiveChannel(channelId, archived = true) {
    return this.request('POST', `/api/chat/channels/${channelId}/archive`, { body: { archived } });
  }

  markRead(channelId, messageId) {
    return this.request('POST', `/api/chat/channels/${channelId}/read`, {
      body: messageId != null ? { message_id: messageId } : {},
    });
  }

  starChannel(channelId, starred) {
    return this.request('POST', `/api/chat/channels/${channelId}/star`, { body: { starred } });
  }

  setNotifications(channelId, level) {
    return this.request('POST', `/api/chat/channels/${channelId}/notifications`, { body: { level } });
  }

  listMembers(channelId) {
    return this.request('GET', `/api/chat/channels/${channelId}/members`);
  }

  addMembers(channelId, userIds) {
    return this.request('POST', `/api/chat/channels/${channelId}/members`, { body: { user_ids: userIds } });
  }

  removeMember(channelId, userId) {
    return this.request('DELETE', `/api/chat/channels/${channelId}/members/${userId}`);
  }

  // Messages
  listMessages(channelId, params = {}) {
    const qs = new URLSearchParams();
    if (params.before_id) qs.set('before_id', String(params.before_id));
    if (params.after_id) qs.set('after_id', String(params.after_id));
    if (params.around_id) qs.set('around_id', String(params.around_id));
    if (params.thread_root_id) qs.set('thread_root_id', String(params.thread_root_id));
    if (params.limit) qs.set('limit', String(params.limit));
    const q = qs.toString();
    return this.request('GET', `/api/chat/channels/${channelId}/messages${q ? `?${q}` : ''}`);
  }

  postMessage(channelId, payload) {
    return this.request('POST', `/api/chat/channels/${channelId}/messages`, { body: payload });
  }

  editMessage(messageId, message) {
    return this.request('PATCH', `/api/chat/messages/${messageId}`, { body: { message } }).catch((e) => {
      if (e.status === 405 || e.status === 404) {
        return this.request('PUT', `/api/chat/messages/${messageId}`, { body: { message } });
      }
      throw e;
    });
  }

  deleteMessage(messageId) {
    return this.request('DELETE', `/api/chat/messages/${messageId}`);
  }

  react(messageId, emoji) {
    return this.request('POST', `/api/chat/messages/${messageId}/react`, { body: { emoji } });
  }

  pinMessage(messageId, pinned = true) {
    return this.request('POST', `/api/chat/messages/${messageId}/pin`, { body: { pinned } });
  }

  getThread(messageId) {
    return this.request('GET', `/api/chat/messages/${messageId}/thread`);
  }

  search(query, filters = {}) {
    const qs = new URLSearchParams({ q: query || '' });
    Object.entries(filters).forEach(([k, v]) => {
      if (v != null && v !== '') qs.set(k, String(v));
    });
    return this.request('GET', `/api/chat/search?${qs.toString()}`);
  }

  unreadTotal() {
    return this.request('GET', '/api/chat/unread').catch(() => ({ total: null }));
  }

  listUsers({ channelId, q } = {}) {
    const qs = new URLSearchParams();
    if (channelId) qs.set('channel_id', String(channelId));
    if (q) qs.set('q', q);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request('GET', `/api/chat/users${suffix}`);
  }

  createDm(userId) {
    const formData = new FormData();
    formData.append('csrf_token', getCsrfToken());
    return this.request('POST', `/api/chat/direct-message/${userId}`, { formData });
  }

  createGroupDm(userIds, name) {
    return this.request('POST', '/api/chat/group-dm', { body: { user_ids: userIds, name } });
  }

  async uploadAttachments(channelId, files) {
    const formData = new FormData();
    formData.append('csrf_token', getCsrfToken());
    for (const file of files) {
      formData.append('files', file);
    }
    try {
      const data = await this.request('POST', `/api/chat/channels/${channelId}/attachments`, { formData });
      return data.attachments || [];
    } catch (e) {
      if (e.status !== 404 && e.status !== 405) throw e;
    }
    const uploaded = [];
    for (const file of files) {
      const fd = new FormData();
      fd.append('csrf_token', getCsrfToken());
      fd.append('file', file);
      const data = await this.request('POST', `/chat/channels/${channelId}/upload-attachment`, { formData: fd });
      if (data.attachment) uploaded.push(data.attachment);
    }
    return uploaded;
  }
}
