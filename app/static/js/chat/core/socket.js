/**
 * Socket.IO wrapper with 10s polling fallback when realtime is unavailable.
 */

export class ChatSocket {
  constructor({ api, store, onUnread, onTyping } = {}) {
    this.api = api;
    this.store = store;
    this.onUnread = onUnread;
    this.onTyping = onTyping;
    this.socket = null;
    this.joined = new Set();
    this.pollTimer = null;
    this.pollIntervalMs = 10000;
    this.handlers = new Map();
  }

  connect() {
    if (typeof io !== 'function') {
      this._startPolling('no-io');
      return;
    }
    try {
      this.socket = io({ transports: ['websocket', 'polling'] });
    } catch (e) {
      console.warn('Chat socket init failed', e);
      this._startPolling('init-failed');
      return;
    }

    this.socket.on('connect', () => {
      this._stopPolling();
      this.joined.forEach((id) => this.joinChannel(id));
      this._emit('chat:heartbeat', {});
    });

    this.socket.on('disconnect', () => {
      this._startPolling('disconnect');
    });

    const events = [
      'chat:message:new',
      'chat:message:updated',
      'chat:message:deleted',
      'chat:reaction',
      'chat:pin',
      'chat:read',
      'chat:channel:updated',
      'chat:member:changed',
      'chat:unread',
      'chat:typing',
      'presence:update',
      'new_message',
    ];

    events.forEach((ev) => {
      this.socket.on(ev, (payload) => this._handleServerEvent(ev, payload));
    });
  }

  on(event, fn) {
    if (!this.handlers.has(event)) this.handlers.set(event, new Set());
    this.handlers.get(event).add(fn);
    return () => this.handlers.get(event)?.delete(fn);
  }

  joinChannel(channelId) {
    if (!channelId) return;
    this.joined.add(channelId);
    this._emit('chat_join', { channel_id: channelId });
    this._emit('join_channel', { channel_id: channelId });
  }

  leaveChannel(channelId) {
    if (!channelId) return;
    this.joined.delete(channelId);
    this._emit('chat_leave', { channel_id: channelId });
  }

  typing(channelId) {
    this._emit('chat_typing', { channel_id: channelId });
  }

  heartbeat() {
    this._emit('chat:heartbeat', {});
    this._emit('chat_heartbeat', {});
  }

  destroy() {
    this._stopPolling();
    if (this.socket) {
      this.socket.removeAllListeners();
      this.socket.disconnect();
      this.socket = null;
    }
  }

  _emit(event, payload) {
    if (!this.socket || !this.socket.connected) return;
    try {
      this.socket.emit(event, payload);
    } catch (_) {}
  }

  _handleServerEvent(event, payload) {
    if (event === 'chat:typing' || event === 'chat_typing') {
      this.onTyping?.(payload);
      return;
    }
    if (event === 'chat:unread') {
      const total = payload?.total ?? payload;
      if (typeof total === 'number') {
        this.store?.setUnreadTotal(total);
        this.onUnread?.(total);
      }
      return;
    }
    if (event === 'presence:update' && payload?.user_id) {
      this.store?.setPresence(payload.user_id, payload.status || 'offline');
      return;
    }

    let message = payload?.message || payload;
    if (event === 'new_message' && payload && !payload.message) {
      message = payload;
    }

    if (event === 'chat:message:new' || event === 'new_message') {
      if (message?.channel_id) this.store?.upsertMessage(message);
    } else if (event === 'chat:message:updated' || event === 'chat:reaction' || event === 'chat:pin') {
      if (message?.channel_id) this.store?.upsertMessage(message);
    } else if (event === 'chat:message:deleted') {
      if (message?.channel_id && message?.id) {
        this.store?.upsertMessage({ ...message, is_deleted: true, message: '' });
      }
    } else if (event === 'chat:channel:updated' && payload?.channel) {
      this.store?.upsertChannel(payload.channel);
    }

    const set = this.handlers.get(event);
    if (set) set.forEach((fn) => fn(payload));
  }

  _startPolling(reason) {
    if (this.pollTimer) return;
    this.pollTimer = setInterval(() => this._pollTick().catch(() => {}), this.pollIntervalMs);
    if (reason) this._pollTick().catch(() => {});
  }

  _stopPolling() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  async _pollTick() {
    if (!this.api) return;
    const state = this.store?.getState() || {};
    const channelId = state.activeChannelId;
    if (channelId) {
      const list = (state.messagesByChannel || {})[String(channelId)] || [];
      const last = list.filter((m) => m.id && !m._pending).sort((a, b) => b.id - a.id)[0];
      try {
        const data = await this.api.listMessages(channelId, {
          after_id: last?.id,
          limit: 100,
        });
        (data.messages || []).forEach((m) => this.store?.upsertMessage(m));
      } catch (_) {
        /* after_id may be unsupported on older backends — full refresh occasionally */
      }
    }
    try {
      const unread = await this.api.unreadTotal();
      if (typeof unread.total === 'number') {
        this.store?.setUnreadTotal(unread.total);
        this.onUnread?.(unread.total);
      }
    } catch (_) {}
    this.heartbeat();
  }
}
