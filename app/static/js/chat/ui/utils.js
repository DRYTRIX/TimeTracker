/**
 * Shared UI helpers for chat-app and chat-widget.
 */

export const COMMON_EMOJIS = [
  '👍',
  '👎',
  '❤️',
  '🎉',
  '😂',
  '😮',
  '😢',
  '🙏',
  '🔥',
  '✅',
  '👀',
  '💯',
  '🚀',
  '⭐',
  '🤔',
  '😊',
];

const DRAFT_PREFIX = 'tt-chat-draft:';

export function escapeHtml(text) {
  // Quotes too: the result is also used inside attributes.
  return String(text ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

export function escapeAttr(text) {
  return escapeHtml(text);
}

export function formatTime(iso, { dateStyle = false } = {}) {
  if (!iso) return '';
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  if (typeof window.formatUserTime === 'function') {
    return window.formatUserTime(d);
  }
  const opts = window.getUserTimeLocaleOptions?.() || { hour: '2-digit', minute: '2-digit' };
  if (dateStyle) {
    return d.toLocaleString([], { ...opts, month: 'short', day: 'numeric' });
  }
  return d.toLocaleTimeString([], opts);
}

export function channelLabel(channel, currentUserId) {
  if (!channel) return '';
  if (channel.peer?.display_name) return channel.peer.display_name;
  if (channel.channel_type === 'direct' || channel.channel_type === 'group_dm') {
    return channel.name || 'Direct message';
  }
  return channel.name || 'Channel';
}

export function channelIcon(channel) {
  if (!channel) return 'fa-hashtag';
  if (channel.channel_type === 'direct') return 'fa-user';
  if (channel.channel_type === 'group_dm') return 'fa-users';
  return channel.channel_type === 'private' ? 'fa-lock' : 'fa-hashtag';
}

export function saveDraft(channelId, text) {
  if (!channelId) return;
  try {
    const key = DRAFT_PREFIX + channelId;
    if (!text) localStorage.removeItem(key);
    else localStorage.setItem(key, text);
  } catch (_) {}
}

export function loadDraft(channelId) {
  if (!channelId) return '';
  try {
    return localStorage.getItem(DRAFT_PREFIX + channelId) || '';
  } catch (_) {
    return '';
  }
}

export function setUnreadBadges(total) {
  const n = Number(total) || 0;
  const label = n > 99 ? '99+' : String(n);
  for (const id of ['chatUnreadBadge', 'topbarChatUnread']) {
    const el = document.getElementById(id);
    if (!el) continue;
    if (n > 0) {
      el.textContent = label;
      el.classList.remove('hidden');
      el.setAttribute('aria-hidden', 'false');
    } else {
      el.textContent = '0';
      el.classList.add('hidden');
      el.setAttribute('aria-hidden', 'true');
    }
  }
  try {
    const base = document.title.replace(/^\(\d+\+?\)\s*/, '');
    document.title = n > 0 ? `(${label}) ${base}` : base;
  } catch (_) {}
}

export function isChatWorkspacePath() {
  const p = window.location.pathname || '';
  return p === '/chat' || p.startsWith('/chat/');
}

export function parseInitialChannelId() {
  const root = document.getElementById('chatApp');
  const fromData = root?.dataset?.initialChannel;
  if (fromData) return parseInt(fromData, 10) || null;
  const params = new URLSearchParams(window.location.search);
  const q = params.get('channel');
  return q ? parseInt(q, 10) || null : null;
}

export function groupMessagesByDay(messages) {
  const groups = [];
  let lastDay = null;
  for (const m of messages || []) {
    const day = (m.created_at || '').slice(0, 10);
    if (day && day !== lastDay) {
      groups.push({ type: 'day', key: day, label: day });
      lastDay = day;
    }
    groups.push({ type: 'message', message: m });
  }
  return groups;
}
