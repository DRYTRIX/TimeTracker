import { ChatApi } from './core/api.js';
import { createChatStore } from './core/store.js';
import { ChatSocket } from './core/socket.js';
import {
  COMMON_EMOJIS,
  channelIcon,
  channelLabel,
  escapeHtml,
  formatTime,
  isChatWorkspacePath,
  loadDraft,
  saveDraft,
  setUnreadBadges,
} from './ui/utils.js';

(() => {
  if (window.__ttChatWidgetLoaded) return;
  if (isChatWorkspacePath()) {
    const wrap = document.getElementById('persistentChatWidget');
    if (wrap) wrap.classList.add('hidden');
    window.__ttChatWidgetLoaded = true;
    return;
  }

  const api = new ChatApi({ quiet: true });
  const store = createChatStore({
    view: 'list',
    channels: [],
    activeChannelId: null,
    messagesByChannel: {},
    unreadTotal: 0,
  });

  const els = {
    root: document.getElementById('persistentChatWidget'),
    toggle: document.getElementById('chatWidgetToggle'),
    panel: document.getElementById('chatWidgetPanel'),
    listView: document.getElementById('chatWidgetListView'),
    convoView: document.getElementById('chatWidgetConvoView'),
    channelList: document.getElementById('chatWidgetChannelList'),
    title: document.getElementById('chatWidgetTitle'),
    messages: document.getElementById('chatWidgetMessagesContainer'),
    empty: document.getElementById('chatWidgetEmpty'),
    form: document.getElementById('chatWidgetMessageForm'),
    input: document.getElementById('chatWidgetMessageInput'),
    viewFull: document.getElementById('chatWidgetViewFull'),
    back: document.getElementById('chatWidgetBackBtn'),
    newMsg: document.getElementById('chatWidgetNewMessageBtn'),
    minimize: document.getElementById('chatWidgetMinimizeBtn'),
  };

  if (!els.root || !els.toggle || !els.panel) {
    window.__ttChatWidgetLoaded = true;
    return;
  }

  let socket;
  const LS_KEY = 'tt-chat-widget-v1';

  function loadUiState() {
    try {
      return JSON.parse(localStorage.getItem(LS_KEY) || '{}');
    } catch (_) {
      return {};
    }
  }

  function saveUiState(patch) {
    try {
      const cur = loadUiState();
      localStorage.setItem(LS_KEY, JSON.stringify({ ...cur, ...patch }));
    } catch (_) {}
  }

  function renderChannelRow(channel, active) {
    const unread = channel.unread_count || 0;
    const mention = channel.mention_count || 0;
    const badge =
      mention > 0
        ? `<span class="ml-auto bg-rose-500 text-white text-[10px] px-1.5 rounded-full">@${mention}</span>`
        : unread > 0
          ? `<span class="ml-auto bg-primary text-white text-[10px] px-1.5 rounded-full">${unread > 99 ? '99+' : unread}</span>`
          : '';
    const name = escapeHtml(channelLabel(channel, store.getState().currentUserId));
    const icon = channelIcon(channel);
    return `<button type="button" data-channel-id="${channel.id}" class="w-full flex items-center gap-2 px-2 py-2 rounded-lg text-left text-sm hover:bg-background-light dark:hover:bg-background-dark ${
      active ? 'bg-primary/10 text-primary font-semibold' : ''
    }"><i class="fas ${icon} text-xs opacity-70 w-4"></i><span class="truncate flex-1">${name}</span>${badge}</button>`;
  }

  function renderList() {
    const st = store.getState();
    const channels = (st.channels || []).filter((c) => c.channel_type !== 'direct' && c.channel_type !== 'group_dm');
    const dms = (st.channels || []).filter((c) => c.channel_type === 'direct' || c.channel_type === 'group_dm');
    const active = st.activeChannelId;
    const sections = [
      { title: 'Channels', items: channels },
      { title: 'Direct messages', items: dms },
    ];
    if (!els.channelList) return;
    els.channelList.innerHTML = sections
      .map(
        (sec) =>
          `<div class="mb-3"><div class="text-[10px] font-semibold uppercase tracking-wide text-text-muted-light dark:text-text-muted-dark px-2 mb-1">${escapeHtml(
            sec.title
          )}</div><div class="space-y-0.5">${
            sec.items.length
              ? sec.items.map((c) => renderChannelRow(c, c.id === active)).join('')
              : `<p class="text-xs text-text-muted-light dark:text-text-muted-dark px-2 py-1">—</p>`
          }</div></div>`
      )
      .join('');
    els.channelList.querySelectorAll('[data-channel-id]').forEach((btn) => {
      btn.addEventListener('click', () => openConversation(parseInt(btn.dataset.channelId, 10)));
    });
  }

  function renderMessages() {
    const st = store.getState();
    const cid = st.activeChannelId;
    const list = (st.messagesByChannel || {})[String(cid)] || [];
    if (!els.messages) return;
    if (!cid) {
      els.messages.innerHTML = '';
      return;
    }
    if (!list.length) {
      els.messages.innerHTML = `<div class="text-center text-sm text-text-muted-light dark:text-text-muted-dark py-8">No messages yet</div>`;
      return;
    }
    els.messages.innerHTML = list
      .map((msg) => {
        const name = escapeHtml(msg.display_name || msg.username || 'User');
        const body = msg.message_html
          ? msg.message_html
          : `<span class="whitespace-pre-wrap">${escapeHtml(msg.message || '')}</span>`;
        return `<article class="flex gap-2 mb-3"><div class="w-8 h-8 rounded-full bg-primary/15 text-primary flex items-center justify-center text-xs font-bold shrink-0">${escapeHtml(
          (name[0] || 'U').toUpperCase()
        )}</div><div class="min-w-0 flex-1"><header class="flex items-baseline gap-2"><span class="font-semibold text-sm">${name}</span><time class="text-[10px] text-text-muted-light dark:text-text-muted-dark">${escapeHtml(
          formatTime(msg.created_at)
        )}</time></header><div class="text-sm chat-message-body">${body}</div></article>`;
      })
      .join('');
    els.messages.scrollTop = els.messages.scrollHeight;
  }

  function refreshBadgesFromChannels() {
    const st = store.getState();
    if (typeof st.unreadTotal === 'number') {
      setUnreadBadges(st.unreadTotal);
      return;
    }
    const sum = (st.channels || []).reduce((acc, c) => acc + (c.unread_count || 0), 0);
    setUnreadBadges(sum);
  }

  async function refreshChannels() {
    try {
      const data = await api.listSidebar();
      const channels = data.channels || data.sidebar || [];
      store.setChannels(channels);
      renderList();
      refreshBadgesFromChannels();
    } catch (e) {
      console.warn('Widget channels load failed', e);
    }
  }

  async function refreshUnread() {
    try {
      const data = await api.unreadTotal();
      if (typeof data.total === 'number') store.setUnreadTotal(data.total);
    } catch (_) {}
    refreshBadgesFromChannels();
  }

  async function loadMessages(channelId) {
    const data = await api.listMessages(channelId, { limit: 60 });
    store.setMessages(channelId, data.messages || []);
    renderMessages();
    const list = (data.messages || []).filter((m) => m.id);
    const last = list[list.length - 1];
    if (last) api.markRead(channelId, last.id).catch(() => {});
  }

  function openConversation(channelId) {
    if (!channelId) return;
    const ch = (store.getState().channels || []).find((c) => c.id === channelId);
    store.patch({ activeChannelId: channelId, view: 'convo' });
    saveUiState({ open: true, channelId, view: 'convo' });
    els.listView?.classList.add('hidden');
    els.convoView?.classList.remove('hidden');
    els.back?.classList.remove('hidden');
    els.empty?.classList.add('hidden');
    if (els.title) els.title.textContent = channelLabel(ch, store.getState().currentUserId);
    if (els.viewFull) els.viewFull.href = `/chat?channel=${channelId}`;
    if (els.input) els.input.value = loadDraft(channelId);
    socket?.joinChannel(channelId);
    loadMessages(channelId).catch(console.error);
    renderList();
  }

  function showList() {
    store.patch({ view: 'list' });
    saveUiState({ view: 'list' });
    els.listView?.classList.remove('hidden');
    els.convoView?.classList.add('hidden');
    els.back?.classList.add('hidden');
    if (els.title) els.title.textContent = 'Chat';
  }

  function openPanel() {
    els.toggle.classList.add('hidden');
    els.panel.classList.remove('hidden');
    saveUiState({ open: true });
    refreshChannels();
  }

  function closePanel() {
    els.toggle.classList.remove('hidden');
    els.panel.classList.add('hidden');
    saveUiState({ open: false });
  }

  function togglePanel() {
    if (els.panel.classList.contains('hidden')) openPanel();
    else closePanel();
  }

  async function sendMessage(e) {
    e?.preventDefault();
    const cid = store.getState().activeChannelId;
    const text = (els.input?.value || '').trim();
    if (!cid || !text) return;
    els.input.value = '';
    saveDraft(cid, '');
    try {
      const res = await api.postMessage(cid, { message: text });
      if (res.message) store.upsertMessage(res.message);
      renderMessages();
      refreshChannels();
    } catch (err) {
      console.error(err);
      if (els.input) els.input.value = text;
      saveDraft(cid, text);
    }
  }

  store.subscribe(() => {
    refreshBadgesFromChannels();
  });

  els.form?.addEventListener('submit', sendMessage);
  els.input?.addEventListener('input', () => {
    const cid = store.getState().activeChannelId;
    saveDraft(cid, els.input.value);
  });
  els.back?.addEventListener('click', showList);
  els.toggle?.addEventListener('click', togglePanel);
  els.minimize?.addEventListener('click', closePanel);
  els.newMsg?.addEventListener('click', () => {
    if (typeof window.openChatNewMessageModal === 'function') window.openChatNewMessageModal();
    else if (typeof window.openChatUserSelector === 'function') window.openChatUserSelector();
  });

  socket = new ChatSocket({
    api,
    store,
    onUnread: setUnreadBadges,
  });
  socket.connect();
  store.subscribe(renderMessages);

  const saved = loadUiState();
  store.patch({ currentUserId: parseInt(document.body.dataset.userId || '0', 10) || null });
  refreshChannels().then(() => {
    if (saved.open) openPanel();
    if (saved.channelId && saved.view === 'convo') openConversation(saved.channelId);
  });
  refreshUnread();
  setInterval(() => {
    if (!document.hidden) {
      refreshUnread();
      if (!els.panel.classList.contains('hidden')) refreshChannels();
    }
  }, 30000);

  window.toggleChatWidget = togglePanel;
  window.openChatWidget = openPanel;
  window.closeChatWidget = closePanel;
  window.loadChatWidgetChannel = openConversation;
  window.loadChatWidgetChannels = refreshChannels;

  window.__ttChatWidgetLoaded = true;
})();
