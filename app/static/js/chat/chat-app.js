import { ChatApi } from './core/api.js';
import { createChatStore } from './core/store.js';
import { ChatSocket } from './core/socket.js';
import {
  COMMON_EMOJIS,
  channelIcon,
  channelLabel,
  escapeAttr,
  escapeHtml,
  formatTime,
  groupMessagesByDay,
  loadDraft,
  parseInitialChannelId,
  saveDraft,
  setUnreadBadges,
} from './ui/utils.js';

(() => {
  const root = document.getElementById('chatApp');
  if (!root || window.__ttChatAppLoaded) return;

  const api = new ChatApi({});
  const currentUserId = parseInt(root.dataset.userId || '0', 10) || null;
  const store = createChatStore({
    currentUserId,
    channels: [],
    activeChannelId: parseInitialChannelId(),
    messagesByChannel: {},
    rightPanel: null,
    threadRoot: null,
    members: [],
    pendingFiles: [],
    mentionQuery: null,
    loadingMessages: false,
    searchResults: [],
  });

  const $ = (sel) => root.querySelector(sel) || document.querySelector(sel);

  const els = {
    sidebar: $('#chatSidebar'),
    starred: $('#chatStarredList'),
    channels: $('#chatChannelList'),
    dms: $('#chatDmList'),
    headerTitle: $('#chatHeaderTitle'),
    headerTopic: $('#chatHeaderTopic'),
    messageList: $('#chatMessageList'),
    composer: $('#chatComposerInput'),
    composerForm: $('#chatComposerForm'),
    right: $('#chatRightPanel'),
    thread: $('#chatThreadPanel'),
    info: $('#chatInfoPanel'),
    search: $('#chatSearchPanel'),
    live: $('#chatLiveRegion'),
    loadOlder: $('#chatLoadOlder'),
    attachInput: $('#chatAttachInput'),
    attachPreview: $('#chatAttachPreview'),
    emojiPicker: $('#chatEmojiPicker'),
    mentionMenu: $('#chatMentionMenu'),
    empty: $('#chatEmptyState'),
    main: $('#chatMain'),
  };

  let socket;
  let editMessageId = null;
  let typingTimer = null;

  function announce(msg) {
    if (els.live) {
      els.live.textContent = '';
      setTimeout(() => {
        els.live.textContent = msg;
      }, 10);
    }
  }

  function closeModal(id) {
    document.getElementById(id)?.classList.add('hidden');
  }

  function openModal(id) {
    document.getElementById(id)?.classList.remove('hidden');
  }

  window.closeCreateChannelModal = () => closeModal('createChannelModal');
  window.showCreateChannelModal = () => openModal('createChannelModal');
  window.closeBrowseChannelsModal = () => closeModal('browseChannelsModal');
  window.showBrowseChannelsModal = () => {
    openModal('browseChannelsModal');
    loadBrowseChannels();
  };
  window.openChatNewMessageModal = () => {
    openModal('newMessageModal');
    loadNewMessageUsers();
  };
  window.closeChatNewMessageModal = () => closeModal('newMessageModal');

  root.querySelectorAll('[data-chat-modal-close]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-chat-modal-close');
      if (id) closeModal(id);
    });
  });

  root.querySelectorAll('[data-overlay]').forEach((ov) => {
    ov.addEventListener('click', () => {
      ov.closest('.fixed')?.classList.add('hidden');
    });
  });

  function partitionChannels(channels) {
    const starred = [];
    const regular = [];
    const dms = [];
    for (const c of channels || []) {
      const starredFlag = c.membership?.is_starred || c.is_starred;
      if (c.channel_type === 'direct' || c.channel_type === 'group_dm') dms.push(c);
      else if (starredFlag) starred.push(c);
      else regular.push(c);
    }
    return { starred, regular, dms };
  }

  function rowHtml(channel, active) {
    const unread = channel.unread_count || 0;
    const bold = unread > 0 ? 'font-semibold' : '';
    const badge =
      unread > 0
        ? `<span class="shrink-0 bg-primary text-white text-[10px] min-w-[1.25rem] h-5 px-1 rounded-full flex items-center justify-center">${unread > 99 ? '99+' : unread}</span>`
        : '';
    const icon = channelIcon(channel);
    const name = escapeHtml(channelLabel(channel, currentUserId));
    const peerStatus = channel.peer?.status;
    const dot =
      channel.channel_type === 'direct' && peerStatus
        ? `<span class="w-2 h-2 rounded-full ${peerStatus === 'online' ? 'bg-green-500' : peerStatus === 'away' ? 'bg-yellow-500' : 'bg-gray-400'}"></span>`
        : '';
    return `<button type="button" data-chat-channel="${channel.id}" class="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-left text-sm hover:bg-background-light dark:hover:bg-background-dark ${
      active ? 'bg-primary/10 border-l-2 border-primary' : ''
    } ${bold}"><i class="fas ${icon} text-xs w-4 opacity-70"></i>${dot}<span class="truncate flex-1">${name}</span>${badge}</button>`;
  }

  function renderSidebar() {
    const st = store.getState();
    const { starred, regular, dms } = partitionChannels(st.channels);
    const active = st.activeChannelId;
    if (els.starred)
      els.starred.innerHTML = starred.length
        ? starred.map((c) => rowHtml(c, c.id === active)).join('')
        : `<p class="text-xs text-text-muted-light dark:text-text-muted-dark px-3 py-1">${escapeHtml(
            root.dataset.emptyStarred || 'No starred channels'
          )}</p>`;
    if (els.channels) els.channels.innerHTML = regular.map((c) => rowHtml(c, c.id === active)).join('');
    if (els.dms)
      els.dms.innerHTML = dms.length
        ? dms.map((c) => rowHtml(c, c.id === active)).join('')
        : `<p class="text-xs text-text-muted-light dark:text-text-muted-dark px-3 py-1">—</p>`;
    root.querySelectorAll('[data-chat-channel]').forEach((btn) => {
      btn.addEventListener('click', () => selectChannel(parseInt(btn.dataset.chatChannel, 10)));
    });
  }

  function renderHeader(channel) {
    if (!channel) {
      if (els.headerTitle) els.headerTitle.textContent = '';
      if (els.headerTopic) els.headerTopic.textContent = '';
      return;
    }
    if (els.headerTitle) els.headerTitle.textContent = channelLabel(channel, currentUserId);
    const topic = channel.topic || channel.description || '';
    if (els.headerTopic) {
      els.headerTopic.textContent = topic;
      els.headerTopic.classList.toggle('hidden', !topic);
    }
  }

  function messageActions(msg) {
    if (msg.is_deleted) return '';
    const mine = msg.user_id === currentUserId;
    return `<div class="chat-msg-actions opacity-0 group-hover:opacity-100 flex gap-1">
      <button type="button" data-react="${msg.id}" class="text-xs px-1 rounded hover:bg-background-light dark:hover:bg-background-dark" title="React">😀</button>
      <button type="button" data-thread="${msg.id}" class="text-xs px-1 rounded hover:bg-background-light dark:hover:bg-background-dark" title="Thread">💬</button>
      ${mine ? `<button type="button" data-edit="${msg.id}" class="text-xs px-1 rounded hover:bg-background-light dark:hover:bg-background-dark">Edit</button>` : ''}
      ${mine ? `<button type="button" data-del="${msg.id}" class="text-xs px-1 rounded hover:bg-background-light dark:hover:bg-background-dark">Delete</button>` : ''}
    </div>`;
  }

  function renderReactions(msg) {
    const rx = msg.reactions || {};
    const keys = Object.keys(rx);
    if (!keys.length) return '';
    return `<div class="flex flex-wrap gap-1 mt-1">${keys
      .map((emoji) => {
        const bucket = rx[emoji];
        const count = bucket?.count ?? (Array.isArray(bucket) ? bucket.length : 0);
        const me = bucket?.me ? 'ring-1 ring-primary' : '';
        return `<button type="button" data-toggle-react="${msg.id}" data-emoji="${escapeAttr(emoji)}" class="text-xs px-1.5 py-0.5 rounded-full bg-background-light dark:bg-background-dark ${me}">${escapeHtml(
          emoji
        )} ${count || ''}</button>`;
      })
      .join('')}</div>`;
  }

  function renderMessageList() {
    const st = store.getState();
    const cid = st.activeChannelId;
    if (!cid || !els.messageList) return;
    const messages = (st.messagesByChannel || {})[String(cid)] || [];
    if (!messages.length) {
      els.messageList.innerHTML = `<div class="flex flex-col items-center justify-center py-16 text-text-muted-light dark:text-text-muted-dark"><i class="fas fa-comments text-4xl mb-3 opacity-40"></i><p>${escapeHtml(
        root.dataset.emptyMessages || 'No messages yet — say hello!'
      )}</p></div>`;
      return;
    }
    const groups = groupMessagesByDay(messages.filter((m) => !m.thread_root_id || m.thread_root_id === m.id));
    els.messageList.innerHTML = groups
      .map((g) => {
        if (g.type === 'day') {
          return `<div class="flex items-center gap-3 my-4" role="separator"><span class="h-px flex-1 bg-border-light dark:bg-border-dark"></span><span class="text-xs text-text-muted-light dark:text-text-muted-dark">${escapeHtml(
            formatTime(g.label + 'T12:00:00', { dateStyle: true })
          )}</span><span class="h-px flex-1 bg-border-light dark:bg-border-dark"></span></div>`;
        }
        const msg = g.message;
        const name = escapeHtml(msg.display_name || msg.username || 'User');
        const body = msg.message_html
          ? msg.message_html
          : `<span class="whitespace-pre-wrap">${escapeHtml(msg.message || '')}</span>`;
        const thread =
          msg.reply_count > 0
            ? `<button type="button" data-thread="${msg.id}" class="text-xs text-primary mt-1">${msg.reply_count} repl${
                msg.reply_count === 1 ? 'y' : 'ies'
              }</button>`
            : '';
        return `<article class="group relative flex gap-3 py-1 px-2 rounded-lg hover:bg-background-light/60 dark:hover:bg-background-dark/40" data-message-id="${msg.id}">
          <div class="w-9 h-9 rounded-full bg-primary/15 text-primary flex items-center justify-center text-sm font-bold shrink-0">${escapeHtml(
            (name[0] || 'U').toUpperCase()
          )}</div>
          <div class="min-w-0 flex-1">
            <header class="flex items-center gap-2 flex-wrap">
              <span class="font-semibold text-sm">${name}</span>
              <time class="text-[11px] text-text-muted-light dark:text-text-muted-dark">${escapeHtml(
                formatTime(msg.created_at)
              )}</time>
              ${msg.is_edited ? '<span class="text-[10px] text-text-muted-light dark:text-text-muted-dark">(edited)</span>' : ''}
              ${messageActions(msg)}
            </header>
            <div class="text-sm chat-message-body prose-chat max-w-none">${body}</div>
            ${renderAttachments(msg)}
            ${renderReactions(msg)}
            ${thread}
          </div>
        </article>`;
      })
      .join('');
    bindMessageInteractions();
    if (st.scrollPinnedBottom) {
      els.messageList.scrollTop = els.messageList.scrollHeight;
    }
  }

  function renderAttachments(msg) {
    const atts = msg.attachments || [];
    if (!atts.length && !msg.attachment_url) return '';
    const items = atts.length
      ? atts
      : [{ url: msg.attachment_url, filename: msg.attachment_filename, mime_type: null, preview_url: null }];
    return `<div class="mt-2 flex flex-wrap gap-2">${items
      .map((a) => {
        const fn = escapeHtml(a.filename || 'file');
        if ((a.mime_type || '').startsWith('image/') && (a.preview_url || a.url)) {
          return `<a href="${escapeAttr(a.url)}" class="block"><img src="${escapeAttr(
            a.preview_url || a.url
          )}" alt="${fn}" class="max-h-40 rounded-lg border border-border-light dark:border-border-dark" loading="lazy"></a>`;
        }
        return `<a href="${escapeAttr(a.url)}" class="text-sm text-primary hover:underline flex items-center gap-1"><i class="fas fa-paperclip"></i>${fn}</a>`;
      })
      .join('')}</div>`;
  }

  function bindMessageInteractions() {
    root.querySelectorAll('[data-thread]').forEach((btn) => {
      btn.addEventListener('click', () => openThread(parseInt(btn.dataset.thread, 10)));
    });
    root.querySelectorAll('[data-edit]').forEach((btn) => {
      btn.addEventListener('click', () => startEdit(parseInt(btn.dataset.edit, 10)));
    });
    root.querySelectorAll('[data-del]').forEach((btn) => {
      btn.addEventListener('click', () => deleteMsg(parseInt(btn.dataset.del, 10)));
    });
    root.querySelectorAll('[data-react]').forEach((btn) => {
      btn.addEventListener('click', (e) => showEmojiForMessage(e, parseInt(btn.dataset.react, 10)));
    });
    root.querySelectorAll('[data-toggle-react]').forEach((btn) => {
      btn.addEventListener('click', () =>
        toggleReaction(parseInt(btn.dataset.toggleReact, 10), btn.dataset.emoji)
      );
    });
  }

  function setRightPanel(mode) {
    store.setRightPanel(mode);
    els.right?.classList.toggle('hidden', !mode);
    els.thread?.classList.toggle('hidden', mode !== 'thread');
    els.info?.classList.toggle('hidden', mode !== 'info');
    els.search?.classList.toggle('hidden', mode !== 'search');
    els.main?.classList.toggle('lg:col-span-2', !!mode);
  }

  async function refreshChannels() {
    const data = await api.listSidebar();
    store.setChannels(data.channels || data.sidebar || []);
    const sw = $('#chatQuickSwitch');
    if (sw) {
      const cur = store.getState().activeChannelId;
      sw.innerHTML =
        `<option value="">${escapeHtml(root.dataset.quickSwitch || 'Quick switch…')}</option>` +
        (store.getState().channels || [])
          .map(
            (c) =>
              `<option value="${c.id}" ${c.id === cur ? 'selected' : ''}>${escapeHtml(channelLabel(c, currentUserId))}</option>`
          )
          .join('');
    }
    renderSidebar();
    const total =
      typeof data.unread_total === 'number'
        ? data.unread_total
        : (data.channels || []).reduce((a, c) => a + (c.unread_count || 0), 0);
    store.setUnreadTotal(total);
    setUnreadBadges(total);
  }

  async function selectChannel(channelId, { replaceUrl = true } = {}) {
    if (!channelId) return;
    const prev = store.getState().activeChannelId;
    if (prev && prev !== channelId) socket?.leaveChannel(prev);
    store.setActiveChannelId(channelId);
    store.patch({ scrollPinnedBottom: true, pendingFiles: [] });
    setRightPanel(null);
    const ch = (store.getState().channels || []).find((c) => c.id === channelId);
    renderHeader(ch);
    els.empty?.classList.add('hidden');
    els.main?.classList.remove('hidden');
    if (els.composer) els.composer.value = loadDraft(channelId);
    renderAttachPreview();
    renderSidebar();
    socket?.joinChannel(channelId);
    if (replaceUrl) {
      const url = new URL(window.location.href);
      url.searchParams.set('channel', String(channelId));
      window.history.replaceState({}, '', url);
    }
    await loadMessages(channelId);
  }

  async function loadMessages(channelId, { beforeId } = {}) {
    store.patch({ loadingMessages: !!beforeId });
    const data = await api.listMessages(channelId, { before_id: beforeId, limit: 50 });
    const msgs = data.messages || [];
    if (beforeId) {
      const prev = (store.getState().messagesByChannel || {})[String(channelId)] || [];
      store.setMessages(channelId, [...msgs, ...prev]);
      store.patch({ scrollPinnedBottom: false });
    } else {
      store.setMessages(channelId, msgs);
      store.patch({ scrollPinnedBottom: true });
    }
    store.patch({ loadingMessages: false });
    renderMessageList();
    const last = msgs.filter((m) => m.id).pop();
    if (last && !beforeId) api.markRead(channelId, last.id).catch(() => {});
  }

  async function sendMessage(e) {
    e?.preventDefault();
    const cid = store.getState().activeChannelId;
    if (!cid) return;
    const text = (els.composer?.value || '').trim();
    const files = store.getState().pendingFiles || [];
    if (!text && !files.length) return;
    if (editMessageId) {
      await api.editMessage(editMessageId, text);
      editMessageId = null;
      els.composer.value = '';
      saveDraft(cid, '');
      await loadMessages(cid);
      return;
    }
    let attachments = [];
    if (files.length) {
      attachments = await api.uploadAttachments(cid, files);
    }
    const localId = `local-${Date.now()}`;
    const optimistic = {
      _localId: localId,
      _pending: true,
      id: localId,
      channel_id: cid,
      user_id: currentUserId,
      message: text,
      created_at: new Date().toISOString(),
      display_name: root.dataset.userName || 'You',
    };
    store.upsertMessage(optimistic);
    store.patch({ scrollPinnedBottom: true, pendingFiles: [] });
    renderMessageList();
    renderAttachPreview();
    els.composer.value = '';
    saveDraft(cid, '');
    try {
      const payload = { message: text };
      if (attachments.length === 1 && !text) {
        const a = attachments[0];
        payload.attachment_url = a.url || a.storage_path;
        payload.attachment_filename = a.filename;
        payload.attachment_size = a.size;
        payload.message_type = 'file';
      } else if (attachments.length) {
        payload.attachments = attachments;
      }
      const st = store.getState();
      if (st.threadRoot) payload.thread_root_id = st.threadRoot;
      const res = await api.postMessage(cid, payload);
      store.setMessages(
        cid,
        (store.getState().messagesByChannel[String(cid)] || []).filter((m) => m._localId !== localId)
      );
      if (res.message) store.upsertMessage(res.message);
      store.patch({ scrollPinnedBottom: true });
      renderMessageList();
      refreshChannels();
      announce('Message sent');
    } catch (err) {
      console.error(err);
      store.upsertMessage({ ...optimistic, _failed: true });
      renderMessageList();
    }
  }

  function renderAttachPreview() {
    if (!els.attachPreview) return;
    const files = store.getState().pendingFiles || [];
    els.attachPreview.innerHTML = files
      .map(
        (f, i) =>
          `<span class="inline-flex items-center gap-1 text-xs bg-background-light dark:bg-background-dark px-2 py-1 rounded-full">${escapeHtml(
            f.name
          )}<button type="button" data-rm-file="${i}" class="text-rose-500">&times;</button></span>`
      )
      .join('');
    els.attachPreview.querySelectorAll('[data-rm-file]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = parseInt(btn.dataset.rmFile, 10);
        const next = [...(store.getState().pendingFiles || [])];
        next.splice(idx, 1);
        store.patch({ pendingFiles: next });
        renderAttachPreview();
      });
    });
  }

  function addFiles(fileList) {
    const next = [...(store.getState().pendingFiles || []), ...Array.from(fileList || [])];
    store.patch({ pendingFiles: next.slice(0, 10) });
    renderAttachPreview();
  }

  async function openThread(messageId) {
    setRightPanel('thread');
    store.patch({ threadRoot: messageId });
    const data = await api.getThread(messageId);
    const container = els.thread?.querySelector('[data-thread-messages]');
    if (container) {
      container.innerHTML = (data.messages || [])
        .map((msg) => {
          const body = msg.message_html || escapeHtml(msg.message || '');
          return `<div class="mb-3 text-sm"><span class="font-semibold">${escapeHtml(
            msg.display_name || msg.username || ''
          )}</span>: <span class="chat-message-body">${body}</span></div>`;
        })
        .join('');
    }
  }

  async function openInfo() {
    setRightPanel('info');
    const cid = store.getState().activeChannelId;
    if (!cid) return;
    try {
      const data = await api.getChannel(cid);
      const members = data.members || [];
      const list = els.info?.querySelector('[data-info-members]');
      if (list) {
        list.innerHTML = members
          .map(
            (m) =>
              `<li class="flex items-center gap-2 text-sm py-1"><span class="w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center text-xs">${escapeHtml(
                (m.display_name || m.username || '?')[0]
              )}</span><span>${escapeHtml(m.display_name || m.username || '')}</span></li>`
          )
          .join('');
      }
    } catch (_) {
      const data = await api.listMembers(cid);
      const list = els.info?.querySelector('[data-info-members]');
      if (list) {
        list.innerHTML = (data.members || [])
          .map((m) => `<li class="text-sm py-1">${escapeHtml(m.display_name || m.username || '')}</li>`)
          .join('');
      }
    }
  }

  async function runSearch(q) {
    setRightPanel('search');
    const cid = store.getState().activeChannelId;
    const data = await api.search(q, { channel_id: cid });
    store.patch({ searchResults: data.results || [] });
    const box = els.search?.querySelector('[data-search-results]');
    if (!box) return;
    box.innerHTML = (data.results || [])
      .map((r) => {
        const ch = escapeHtml(r.channel_name || '');
        const snip = escapeHtml(r.snippet || r.message || '');
        return `<button type="button" data-jump-channel="${r.channel_id}" class="w-full text-left p-2 rounded hover:bg-background-light dark:hover:bg-background-dark text-sm"><div class="font-semibold">${ch}</div><p class="text-text-muted-light dark:text-text-muted-dark">${snip}</p></button>`;
      })
      .join('');
    box.querySelectorAll('[data-jump-channel]').forEach((btn) => {
      btn.addEventListener('click', () => selectChannel(parseInt(btn.dataset.jumpChannel, 10)));
    });
  }

  function showEmojiForMessage(ev, messageId) {
    const picker = els.emojiPicker;
    if (!picker) return;
    picker.classList.remove('hidden');
    picker.innerHTML = COMMON_EMOJIS.map(
      (em) =>
        `<button type="button" class="text-xl p-1 hover:bg-background-light dark:hover:bg-background-dark rounded" data-pick="${escapeAttr(
          em
        )}">${em}</button>`
    ).join('');
    picker.dataset.targetMessage = String(messageId);
    const rect = ev.target.getBoundingClientRect();
    picker.style.top = `${rect.bottom + 4}px`;
    picker.style.left = `${rect.left}px`;
    picker.querySelectorAll('[data-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        toggleReaction(messageId, b.dataset.pick);
        picker.classList.add('hidden');
      });
    });
  }

  async function toggleReaction(messageId, emoji) {
    if (!emoji) return;
    const res = await api.react(messageId, emoji);
    const st = store.getState();
    const cid = st.activeChannelId;
    const list = (st.messagesByChannel || {})[String(cid)] || [];
    const msg = list.find((m) => m.id === messageId);
    if (msg && res.reactions) store.upsertMessage({ ...msg, reactions: res.reactions });
    renderMessageList();
  }

  function startEdit(messageId) {
    const st = store.getState();
    const msg = ((st.messagesByChannel || {})[String(st.activeChannelId)] || []).find((m) => m.id === messageId);
    if (!msg) return;
    editMessageId = messageId;
    if (els.composer) {
      els.composer.value = msg.message || '';
      els.composer.focus();
    }
  }

  async function deleteMsg(messageId) {
    if (!(await ttConfirm(root.dataset.confirmDelete || 'Delete this message?'))) return;
    await api.deleteMessage(messageId);
    await loadMessages(store.getState().activeChannelId);
  }

  async function loadBrowseChannels() {
    const box = document.getElementById('browseChannelsList');
    if (!box) return;
    box.innerHTML = `<p class="text-sm text-text-muted-light dark:text-text-muted-dark p-4">Loading…</p>`;
    try {
      const data = await api.browseChannels();
      const channels = data.channels || [];
      box.innerHTML = channels.length
        ? channels
            .map(
              (c) =>
                `<div class="flex items-center justify-between p-3 border-b border-border-light dark:border-border-dark"><div><p class="font-medium"># ${escapeHtml(
                  c.name
                )}</p><p class="text-xs text-text-muted-light dark:text-text-muted-dark">${escapeHtml(
                  c.description || ''
                )}</p></div><button type="button" data-join="${c.id}" class="btn btn-primary btn-sm">Join</button></div>`
            )
            .join('')
        : `<p class="p-4 text-sm text-text-muted-light dark:text-text-muted-dark">No public channels</p>`;
      box.querySelectorAll('[data-join]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          await api.joinChannel(parseInt(btn.dataset.join, 10));
          await refreshChannels();
          closeModal('browseChannelsModal');
        });
      });
    } catch (_) {
      box.innerHTML = `<p class="p-4 text-sm text-text-muted-light dark:text-text-muted-dark">Browse is not available yet.</p>`;
    }
  }

  async function loadNewMessageUsers() {
    const box = document.getElementById('newMessageUsers');
    if (!box) return;
    box.innerHTML = '';
    const data = await api.listUsers({});
    box.innerHTML = (data.users || [])
      .map((u) => {
        const name = escapeHtml(u.display_name || u.username || '');
        const av = u.avatar_url ? escapeAttr(u.avatar_url) : '';
        const initial = escapeHtml((name[0] || 'U').toUpperCase());
        const avatar = av
          ? `<img src="${av}" alt="${name}" class="w-10 h-10 rounded-full object-cover">`
          : `<div class="w-10 h-10 rounded-full bg-primary/15 text-primary flex items-center justify-center font-semibold">${initial}</div>`;
        return `<button type="button" data-dm-user="${u.id}" class="w-full flex items-center gap-3 p-2 rounded-lg hover:bg-background-light dark:hover:bg-background-dark text-left">${avatar}<span class="font-medium">${name}</span></button>`;
      })
      .join('');
    box.querySelectorAll('[data-dm-user]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const res = await api.createDm(parseInt(btn.dataset.dmUser, 10));
        closeModal('newMessageModal');
        await refreshChannels();
        if (res.channel_id) await selectChannel(res.channel_id);
      });
    });
  }

  document.getElementById('createChannelForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const name = (fd.get('name') || '').toString().replace(/^#\s*/, '').trim();
    const isPrivate = fd.get('is_private') === 'on' || fd.get('is_private') === 'true';
    await api.createChannel({
      name,
      description: (fd.get('description') || '').toString() || null,
      channel_type: isPrivate ? 'private' : 'public',
    });
    closeModal('createChannelModal');
    e.target.reset();
    await refreshChannels();
  });

  els.composerForm?.addEventListener('submit', sendMessage);
  els.composer?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
    if (e.key === '@') scheduleMention();
    if (e.key === 'ArrowUp' && !els.composer.value && currentUserId) {
      const list = (store.getState().messagesByChannel || {})[String(store.getState().activeChannelId)] || [];
      const mine = [...list].reverse().find((m) => m.user_id === currentUserId && !m.is_deleted);
      if (mine) startEdit(mine.id);
    }
  });
  els.composer?.addEventListener('input', () => {
    saveDraft(store.getState().activeChannelId, els.composer.value);
    clearTimeout(typingTimer);
    typingTimer = setTimeout(() => socket?.typing(store.getState().activeChannelId), 300);
  });

  els.attachInput?.addEventListener('change', () => addFiles(els.attachInput.files));
  root.addEventListener('dragover', (e) => {
    e.preventDefault();
    root.classList.add('chat-drag-active');
  });
  root.addEventListener('dragleave', () => root.classList.remove('chat-drag-active'));
  root.addEventListener('drop', (e) => {
    e.preventDefault();
    root.classList.remove('chat-drag-active');
    if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files);
  });

  $('#chatBtnBrowse')?.addEventListener('click', () => window.showBrowseChannelsModal());
  $('#chatBtnNewMessage')?.addEventListener('click', () => window.openChatNewMessageModal());
  $('#chatBtnCreateChannel')?.addEventListener('click', () => window.showCreateChannelModal());
  $('#chatBtnInfo')?.addEventListener('click', () => openInfo());
  $('#chatBtnSearch')?.addEventListener('click', () => {
    const q = window.prompt(root.dataset.searchPrompt || 'Search messages');
    if (q) runSearch(q);
  });
  $('#chatEmojiBtn')?.addEventListener('click', () => {
    els.emojiPicker?.classList.toggle('hidden');
    if (els.emojiPicker && !els.emojiPicker.innerHTML) {
      els.emojiPicker.innerHTML = COMMON_EMOJIS.map(
        (em) =>
          `<button type="button" class="text-xl p-1" data-ins="${escapeAttr(em)}">${em}</button>`
      ).join('');
      els.emojiPicker.querySelectorAll('[data-ins]').forEach((b) => {
        b.addEventListener('click', () => {
          if (els.composer) {
            els.composer.value += b.dataset.ins;
            els.composer.focus();
          }
          els.emojiPicker.classList.add('hidden');
        });
      });
    }
  });
  els.loadOlder?.addEventListener('click', () => {
    const cid = store.getState().activeChannelId;
    const list = (store.getState().messagesByChannel || {})[String(cid)] || [];
    const first = list[0];
    if (first?.id) loadMessages(cid, { beforeId: first.id });
  });

  let mentionTimer;
  function scheduleMention() {
    clearTimeout(mentionTimer);
    mentionTimer = setTimeout(showMentionMenu, 200);
  }

  async function showMentionMenu() {
    if (!els.mentionMenu || !els.composer) return;
    const val = els.composer.value;
    const at = val.lastIndexOf('@');
    if (at < 0) return;
    const q = val.slice(at + 1).split(/\s/)[0];
    const cid = store.getState().activeChannelId;
    const data = await api.listUsers({ channelId: cid, q });
    const users = data.users || [];
    if (!users.length) {
      els.mentionMenu.classList.add('hidden');
      return;
    }
    els.mentionMenu.classList.remove('hidden');
    els.mentionMenu.innerHTML = users
      .slice(0, 8)
      .map(
        (u) =>
          `<button type="button" data-mention="${escapeAttr(u.username)}" class="block w-full text-left px-3 py-2 text-sm hover:bg-background-light dark:hover:bg-background-dark">@${escapeHtml(
            u.username
          )}</button>`
      )
      .join('');
    els.mentionMenu.querySelectorAll('[data-mention]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const before = val.slice(0, at);
        els.composer.value = `${before}@${btn.dataset.mention} `;
        els.mentionMenu.classList.add('hidden');
        els.composer.focus();
      });
    });
  }

  socket = new ChatSocket({ api, store, onUnread: setUnreadBadges });
  socket.connect();
  socket.on('chat:message:new', () => {
    renderMessageList();
    refreshChannels();
  });

  store.subscribe(() => {
    renderSidebar();
    renderMessageList();
  });

  (async function init() {
    await refreshChannels();
    const initial = store.getState().activeChannelId;
    if (initial) await selectChannel(initial, { replaceUrl: true });
    else {
      els.empty?.classList.remove('hidden');
      els.main?.classList.add('hidden');
    }
  })().catch(console.error);

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && root.contains(document.activeElement)) {
      e.preventDefault();
      $('#chatQuickSwitch')?.focus();
    }
  });

  $('#chatQuickSwitch')?.addEventListener('change', (e) => {
    const id = parseInt(e.target.value, 10);
    if (id) selectChannel(id);
  });

  window.__ttChatAppLoaded = true;
})();
