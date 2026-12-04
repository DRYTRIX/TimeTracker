/**
 * Lightweight reactive store for chat UI state.
 */

export function createChatStore(initial = {}) {
  let state = { ...initial };
  const listeners = new Set();

  const notify = () => {
    listeners.forEach((fn) => {
      try {
        fn(state);
      } catch (e) {
        console.error('Chat store listener error', e);
      }
    });
  };

  return {
    getState() {
      return state;
    },

    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },

    patch(partial) {
      state = { ...state, ...partial };
      notify();
    },

    setChannels(channels) {
      const byId = {};
      (channels || []).forEach((c) => {
        byId[c.id] = c;
      });
      state = { ...state, channels: channels || [], channelsById: byId };
      notify();
    },

    upsertChannel(channel) {
      const channels = [...(state.channels || [])];
      const idx = channels.findIndex((c) => c.id === channel.id);
      if (idx >= 0) channels[idx] = { ...channels[idx], ...channel };
      else channels.unshift(channel);
      const byId = { ...(state.channelsById || {}), [channel.id]: { ...(byIdFor(state, channel.id)), ...channel } };
      state = { ...state, channels, channelsById: byId };
      notify();
    },

    setActiveChannelId(channelId) {
      state = { ...state, activeChannelId: channelId };
      notify();
    },

    setMessages(channelId, messages, { prepend = false, append = false } = {}) {
      const key = String(channelId);
      const buckets = { ...(state.messagesByChannel || {}) };
      const prev = buckets[key] || [];
      let next = messages || [];
      if (prepend) next = [...next, ...prev];
      else if (append) next = [...prev, ...next];
      else next = [...next];
      next.sort((a, b) => a.id - b.id);
      const dedup = [];
      const seen = new Set();
      for (const m of next) {
        if (seen.has(m.id)) continue;
        seen.add(m.id);
        dedup.push(m);
      }
      buckets[key] = dedup;
      state = { ...state, messagesByChannel: buckets };
      notify();
    },

    upsertMessage(message) {
      if (!message || message.channel_id == null) return;
      const key = String(message.channel_id);
      const buckets = { ...(state.messagesByChannel || {}) };
      const list = [...(buckets[key] || [])];
      const idx = list.findIndex((m) => m.id === message.id || (m._localId && m._localId === message._localId));
      if (idx >= 0) list[idx] = { ...list[idx], ...message };
      else list.push(message);
      list.sort((a, b) => a.id - b.id);
      buckets[key] = list;
      state = { ...state, messagesByChannel: buckets };
      notify();
    },

    removeMessage(channelId, messageId) {
      const key = String(channelId);
      const buckets = { ...(state.messagesByChannel || {}) };
      buckets[key] = (buckets[key] || []).filter((m) => m.id !== messageId);
      state = { ...state, messagesByChannel: buckets };
      notify();
    },

    setThread(threadRootId, messages) {
      const threads = { ...(state.threadsByRoot || {}) };
      threads[String(threadRootId)] = messages || [];
      state = { ...state, threadsByRoot: threads, activeThreadRootId: threadRootId };
      notify();
    },

    setRightPanel(mode) {
      state = { ...state, rightPanel: mode || null };
      notify();
    },

    setUnreadTotal(total) {
      state = { ...state, unreadTotal: total };
      notify();
    },

    setPresence(userId, status) {
      const presence = { ...(state.presence || {}), [userId]: status };
      state = { ...state, presence };
      notify();
    },
  };
}

function byIdFor(state, id) {
  return (state.channelsById && state.channelsById[id]) || {};
}
