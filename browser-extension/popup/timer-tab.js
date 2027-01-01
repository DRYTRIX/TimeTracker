/**
 * Timer tab:
 * - Idle: URL suggestion, unified project+task search, quick project/client/task create,
 *   favorites toggle, billable/tags, and Manual entry mode.
 * - Running: live clock, inline billable/task/backdate/note editing, discard, and 1-click switch.
 */

import { elapsedSecondsFromTimer } from '../lib/api.js';
import {
  colorForProject,
  formatClock,
  formatDurationShort,
  formatHM,
  formatTimeOf,
  noteSuggestions,
  parseDurationInput,
  toLocalIso,
} from '../lib/format.js';
import { icons } from '../lib/icons.js';
import { messages } from '../lib/messages.js';
import { suggestProjectFromUrl } from '../lib/url_suggest.js';
import { createProjectSearch } from './search.js';
import { decodeEntities, displayHtml } from './text.js';

const CLOSED_TASK_STATUSES = new Set(['done', 'cancelled']);
const el = (id) => document.getElementById(id);

export function initTimerTab(ctx) {
  const els = {
    viewIdle: el('view-idle'),
    viewRunning: el('view-running'),
    runCard: el('run-card'),
    urlSuggest: el('url-suggest'),
    urlSuggestIcon: el('url-suggest-icon'),
    urlSuggestTxt: el('url-suggest-txt'),
    searchInput: el('search-input'),
    createCard: el('create-project-card'),
    cpClose: el('cp-close'),
    cpName: el('cp-name'),
    cpClient: el('cp-client'),
    cpNewClientToggle: el('cp-new-client-toggle'),
    cpNewClientWrap: el('cp-new-client-wrap'),
    cpNewClientName: el('cp-new-client-name'),
    cpCancel: el('cp-cancel'),
    cpSave: el('cp-save'),
    recentChiprow: el('recent-chiprow'),
    recentChips: el('recent-chips'),
    favChiprow: el('fav-chiprow'),
    favChips: el('fav-chips'),
    selection: el('selection'),
    selDot: el('sel-dot'),
    selProject: el('sel-project'),
    selClient: el('sel-client'),
    selFav: el('sel-fav'),
    selClear: el('sel-clear'),
    selTask: el('sel-task'),
    selTaskName: el('sel-task-name'),
    selTaskChevron: el('sel-task-chevron'),
    taskMenu: el('task-menu'),
    notes: el('notes'),
    noteSugg: el('note-sugg'),
    noteSuggChips: el('note-sugg-chips'),
    selBillable: el('sel-billable'),
    selBillableIcon: el('sel-billable-icon'),
    selTagIcon: el('sel-tag-icon'),
    selTags: el('sel-tags'),
    modeManual: el('mode-manual'),
    modeManualIcon: el('mode-manual-icon'),
    manualBar: el('manual-bar'),
    manualDuration: el('manual-duration'),
    manualPreview: el('manual-preview'),
    btnStart: el('btn-start'),
    runDot: el('run-dot'),
    runProject: el('run-project'),
    runSub: el('run-sub'),
    recBadge: el('rec-badge'),
    clock: el('clock'),
    runMeta: el('run-meta'),
    runBillable: el('run-billable'),
    runBillableIcon: el('run-billable-icon'),
    runTaskBtn: el('run-task-btn'),
    runTaskLabel: el('run-task-label'),
    runTaskMenu: el('run-task-menu'),
    runBack5: el('run-back5'),
    runBack15: el('run-back15'),
    runNoteInput: el('run-note-input'),
    runNoteSaved: el('run-note-saved'),
    btnPause: el('btn-pause'),
    btnStop: el('btn-stop'),
    btnDiscard: el('btn-discard'),
    quickSwitch: el('quick-switch'),
    quickSwitchChips: el('quick-switch-chips'),
  };

  let searchHandle = null;
  let taskLoadGeneration = 0;
  const taskCache = new Map();
  let manualMode = false;
  let billableSelected = true;
  let discardArmed = false;
  let discardResetTimer = null;
  let noteSavedTimer = null;
  let suggestedProject = null;

  const state = ctx.state;

  // Static icon wiring
  els.urlSuggestIcon.innerHTML = icons.sparkles;
  els.cpClose.innerHTML = icons.x;
  els.selClear.innerHTML = icons.x;
  els.selTaskChevron.innerHTML = icons['chevron-right'];
  els.selBillableIcon.innerHTML = icons.dollar;
  els.selTagIcon.innerHTML = icons.tag;
  els.modeManualIcon.innerHTML = icons.clock;
  els.runBillableIcon.innerHTML = icons.dollar;
  els.runNoteSaved.innerHTML = icons.check;
  els.btnDiscard.innerHTML = icons.trash;

  function selectedProject() {
    return state.projects.find((p) => p.id === state.selected.projectId) || null;
  }

  function selectedTask() {
    if (state.selected.taskId == null) return null;
    const cached = taskCache.get(state.selected.projectId) || [];
    const found = cached.find((t) => t.id === state.selected.taskId);
    if (found) return found;
    return (state.allTasks || []).find((t) => t.id === state.selected.taskId) || null;
  }

  // ── URL tab suggestion ─────────────────────────────────

  async function refreshUrlSuggestion() {
    els.urlSuggest.classList.add('hidden');
    suggestedProject = null;
    try {
      const { url_suggest_enabled = true } = await chrome.storage.local.get('url_suggest_enabled');
      if (!url_suggest_enabled || !chrome.tabs?.query) return;
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs?.[0];
      if (!tab) return;
      const match = suggestProjectFromUrl(tab.url, state.projects);
      if (match && match.id !== state.selected.projectId) {
        suggestedProject = match;
        els.urlSuggestTxt.textContent = `Tab match: ${decodeEntities(match.name)}`;
        els.urlSuggest.classList.remove('hidden');
      }
    } catch {
      /* ignore when tabs API unavailable (e.g., dev preview) */
    }
  }

  els.urlSuggest.addEventListener('click', () => {
    if (!suggestedProject) return;
    selectProject(suggestedProject);
    els.urlSuggest.classList.add('hidden');
  });

  // ── rendering: idle ────────────────────────────────────

  function renderChips() {
    const favorites = state.projects.filter((p) => p.favorite).slice(0, 4);
    const favoriteIds = new Set(favorites.map((p) => p.id));
    const recent = state.projects
      .filter((p) => p.last_used_at && !favoriteIds.has(p.id))
      .slice(0, 3);

    els.favChiprow.hidden = favorites.length === 0;
    els.recentChiprow.hidden = recent.length === 0;
    fillChipRow(els.favChips, favorites);
    fillChipRow(els.recentChips, recent);
  }

  function fillChipRow(container, projects) {
    container.innerHTML = '';
    for (const p of projects) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip';
      chip.classList.toggle('is-selected', p.id === state.selected.projectId);
      const star = p.favorite ? `<span class="r-star">${icons['star-filled']}</span>` : '';
      chip.innerHTML = `<span class="pdot" style="background:${colorForProject(p.id)}"></span>${displayHtml(p.name)}${star}`;
      chip.addEventListener('click', () => {
        selectProject(p);
        searchHandle?.close();
      });
      container.appendChild(chip);
    }
  }

  function renderNoteSuggestions() {
    const suggestions = noteSuggestions(state.recentEntries, 3);
    els.noteSugg.hidden = suggestions.length === 0;
    els.noteSuggChips.innerHTML = '';
    for (const note of suggestions) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip sm';
      chip.textContent = decodeEntities(note);
      chip.addEventListener('click', () => {
        els.notes.value = note;
        els.notes.focus();
      });
      els.noteSuggChips.appendChild(chip);
    }
  }

  function updateStartButton() {
    const project = selectedProject();
    if (!project) {
      els.btnStart.disabled = true;
      els.btnStart.innerHTML = `${icons.play}<span>Select a project</span>`;
      return;
    }
    if (manualMode) {
      const secs = parseDurationInput(els.manualDuration.value);
      els.manualPreview.textContent = secs ? `= ${formatDurationShort(secs)}` : '';
      els.btnStart.disabled = !secs;
      els.btnStart.innerHTML = secs
        ? `${icons.clock}<span>Log ${formatDurationShort(secs)}</span>`
        : `${icons.clock}<span>Enter duration</span>`;
      return;
    }
    els.btnStart.disabled = false;
    els.btnStart.innerHTML = `${icons.play}<span>Start timer</span>`;
  }

  function renderSelection() {
    const project = selectedProject();
    els.selection.classList.toggle('hidden', !project);
    updateStartButton();
    if (!project) return;

    els.selDot.style.background = colorForProject(project.id);
    els.selProject.textContent = decodeEntities(project.name);
    els.selClient.textContent = decodeEntities(project.clientName || '');

    els.selFav.classList.toggle('is-fav', Boolean(project.favorite));
    els.selFav.innerHTML = project.favorite ? icons['star-filled'] : icons.star;
    els.selFav.title = project.favorite ? 'Remove from favorites' : 'Add to favorites';

    const task = selectedTask();
    els.selTaskName.textContent = task ? decodeEntities(task.name) : 'None';

    els.selBillable.classList.toggle('is-on', billableSelected);
    els.selBillable.setAttribute('aria-pressed', String(billableSelected));

    renderNoteSuggestions();
  }

  function renderIdle() {
    renderChips();
    renderSelection();
    void refreshUrlSuggestion();
  }

  // ── rendering: running ─────────────────────────────────

  function runningName(timer) {
    return (
      timer.project ||
      timer.client ||
      (timer.project_id ? messages.projectById(timer.project_id) : messages.timer)
    );
  }

  function resetDiscardArm() {
    discardArmed = false;
    clearTimeout(discardResetTimer);
    els.btnDiscard.classList.remove('is-armed');
    els.btnDiscard.innerHTML = icons.trash;
    els.btnDiscard.title = 'Discard timer';
  }

  function renderQuickSwitch() {
    const runningId = state.timer?.project_id;
    const candidates = state.projects
      .filter((p) => p.id !== runningId && (p.favorite || p.last_used_at))
      .slice(0, 4);

    els.quickSwitch.hidden = candidates.length === 0;
    els.quickSwitchChips.innerHTML = '';
    for (const p of candidates) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip sm';
      chip.innerHTML = `<span class="pdot" style="background:${colorForProject(p.id)}"></span>${displayHtml(p.name)}`;
      chip.title = `Switch to ${decodeEntities(p.name)}`;
      chip.addEventListener('click', () => {
        void startTracking({ projectId: p.id, switchIfRunning: true });
      });
      els.quickSwitchChips.appendChild(chip);
    }
  }

  function renderRunning() {
    const timer = state.timer;
    if (!timer) return;

    const paused = Boolean(timer.paused_at);
    els.runCard.dataset.paused = paused ? '1' : '';
    els.runDot.style.background = colorForProject(timer.project_id);
    els.runProject.textContent = decodeEntities(runningName(timer));
    const parts = [timer.client, timer.task].filter(Boolean);
    els.runSub.textContent = decodeEntities(parts.join(' · '));

    els.recBadge.classList.toggle('is-paused', paused);
    els.recBadge.innerHTML = paused
      ? 'Paused'
      : '<span class="rec-dot"></span>Rec';

    els.btnPause.innerHTML = paused
      ? `${icons.play}<span>Resume</span>`
      : `${icons.pause}<span>Pause</span>`;
    els.btnStop.innerHTML = `${icons.stop}<span>Stop</span>`;

    const billable = timer.billable !== false;
    els.runBillable.classList.toggle('is-on', billable);
    els.runBillable.setAttribute('aria-pressed', String(billable));
    els.runTaskLabel.textContent = timer.task ? decodeEntities(timer.task) : '+ Task';
    els.runTaskBtn.hidden = !timer.project_id;

    if (document.activeElement !== els.runNoteInput) {
      els.runNoteInput.value = decodeEntities(timer.notes || '');
    }

    resetDiscardArm();
    renderQuickSwitch();
    updateClock();
  }

  function updateClock() {
    const timer = state.timer;
    if (!timer) return;
    els.clock.textContent = formatClock(elapsedSecondsFromTimer(timer));

    const meta = [`Started ${formatTimeOf(timer.start_time_utc ?? timer.start_time)}`];
    const breakSeconds = Number(timer.break_seconds) || 0;
    if (breakSeconds > 0) {
      meta.push(
        breakSeconds < 3600
          ? `Break ${Math.round(breakSeconds / 60)}m`
          : `Break ${formatHM(breakSeconds)}h`
      );
    }
    if (state.todaySeconds > 0) {
      meta.push(`Today ${formatHM(state.todaySeconds + elapsedSecondsFromTimer(timer))}`);
    }
    els.runMeta.textContent = meta.join(' · ');
  }

  function render() {
    const running = Boolean(state.timer);
    els.viewRunning.classList.toggle('hidden', !running);
    els.viewIdle.classList.toggle('hidden', running);
    if (running) {
      closeRunTaskMenu();
      renderRunning();
    } else {
      renderIdle();
    }
  }

  // ── selection & favorite actions ───────────────────────

  function selectProject(project, task = null) {
    state.selected.projectId = project.id;
    state.selected.taskId = task ? task.id : null;
    billableSelected = project.billable !== false;
    if (task) {
      const existing = taskCache.get(project.id) || [];
      if (!existing.some((t) => t.id === task.id)) {
        taskCache.set(project.id, [...existing, task]);
      }
    }
    closeCreateProjectSheet();
    renderChips();
    renderSelection();
  }

  function clearSelection() {
    state.selected.projectId = null;
    state.selected.taskId = null;
    renderChips();
    renderSelection();
  }

  els.selFav.addEventListener('click', async () => {
    const project = selectedProject();
    if (!project) return;
    const next = !project.favorite;
    project.favorite = next;
    renderChips();
    renderSelection();
    try {
      if (next) {
        await ctx.client.addFavoriteProject(project.id);
        ctx.showMessage(messages.favoriteAdded, 'success');
      } else {
        await ctx.client.removeFavoriteProject(project.id);
        ctx.showMessage(messages.favoriteRemoved, 'success');
      }
    } catch (error) {
      project.favorite = !next;
      renderChips();
      renderSelection();
      ctx.showMessage(error.message || 'Could not update favorite.');
    }
  });

  els.selBillable.addEventListener('click', () => {
    billableSelected = !billableSelected;
    renderSelection();
  });

  els.modeManual.addEventListener('click', () => {
    manualMode = !manualMode;
    els.modeManual.classList.toggle('is-on', manualMode);
    els.modeManual.setAttribute('aria-pressed', String(manualMode));
    els.manualBar.classList.toggle('hidden', !manualMode);
    if (manualMode) els.manualDuration.focus();
    updateStartButton();
  });

  els.manualDuration.addEventListener('input', updateStartButton);
  els.manualDuration.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !els.btnStart.disabled) els.btnStart.click();
  });
  els.manualBar.querySelectorAll('[data-dur]').forEach((btn) => {
    btn.addEventListener('click', () => {
      els.manualDuration.value = btn.dataset.dur;
      updateStartButton();
    });
  });

  // ── start / switch / manual log ────────────────────────

  async function startTracking({
    projectId,
    clientId = null,
    taskId = null,
    notes = '',
    tags = '',
    billable = null,
    switchIfRunning = false,
  } = {}) {
    const project = state.projects.find((p) => p.id === projectId);
    ctx.clearMessage();
    els.btnStart.disabled = true;
    try {
      const wasRunning = Boolean(state.timer);
      if (wasRunning && switchIfRunning) {
        await ctx.client.stopTimer();
        state.timer = null;
      }

      const result = await ctx.client.startTimer({
        projectId,
        clientId: clientId ?? project?.client_id ?? null,
        taskId,
        notes,
      });
      let timer = result?.timer;

      // Apply billable override or tags if user specified them before start
      if (timer?.id) {
        const patch = {};
        if (billable !== null && Boolean(billable) !== Boolean(timer.billable)) {
          patch.billable = Boolean(billable);
        }
        if (tags) patch.tags = tags;
        if (Object.keys(patch).length) {
          try {
            const updated = await ctx.client.updateTimeEntry(timer.id, patch);
            if (updated?.time_entry) timer = { ...timer, ...updated.time_entry };
          } catch {
            /* non-fatal; timer already started */
          }
        }
      }

      if (timer) {
        applyTimer(timer);
        ctx.showMessage(wasRunning && switchIfRunning ? messages.timerSwitched : messages.timerStarted, 'success');
      }
      const name = timer?.project || project?.name || 'Timer';
      chrome.storage.local.set({
        last_project: { project_id: projectId, task_id: taskId || null, name },
      });
      els.notes.value = '';
      els.selTags.value = '';
      ctx.refreshInsights();
      ctx.refreshRecents();
    } catch (error) {
      await handleStartConflict(error);
    } finally {
      updateStartButton();
    }
  }

  async function logManualEntry() {
    const project = selectedProject();
    const durationSeconds = parseDurationInput(els.manualDuration.value);
    if (!project || !durationSeconds) return;

    els.btnStart.disabled = true;
    ctx.clearMessage();
    try {
      const end = new Date();
      const start = new Date(end.getTime() - durationSeconds * 1000);
      await ctx.client.createTimeEntry({
        projectId: project.id,
        taskId: state.selected.taskId,
        startTime: toLocalIso(start),
        endTime: toLocalIso(end),
        durationSeconds,
        notes: els.notes.value.trim(),
        tags: els.selTags.value.trim(),
        billable: billableSelected,
      });
      chrome.storage.local.set({
        last_project: {
          project_id: project.id,
          task_id: state.selected.taskId || null,
          name: project.name,
        },
      });
      els.manualDuration.value = '';
      els.notes.value = '';
      els.selTags.value = '';
      els.manualPreview.textContent = '';
      ctx.showMessage(messages.entryLogged, 'success');
      ctx.refreshAll();
    } catch (error) {
      ctx.showMessage(error.message || 'Could not log time.');
    } finally {
      updateStartButton();
    }
  }

  async function handleStartConflict(error) {
    const isConflict =
      error.status === 409 ||
      error.code === 'CONFLICT' ||
      error.code === 'timer_already_running';
    if (isConflict) {
      if (error.data?.timer) {
        applyTimer(error.data.timer);
        ctx.showMessage(messages.alreadyRunning, 'success');
        return;
      }
      try {
        const status = await ctx.client.getTimerStatus();
        if (status?.active && status?.timer) {
          applyTimer(status.timer);
          ctx.showMessage(messages.alreadyRunning, 'success');
          return;
        }
      } catch {
        /* fall through */
      }
    }
    ctx.showMessage(error.message || messages.startError);
  }

  function applyTimer(timer) {
    state.timer = timer || null;
    ctx.notifyBackground();
    render();
  }

  els.btnStart.addEventListener('click', () => {
    const project = selectedProject();
    if (!project) return;
    if (manualMode) {
      void logManualEntry();
      return;
    }
    void startTracking({
      projectId: project.id,
      taskId: state.selected.taskId,
      notes: els.notes.value.trim(),
      tags: els.selTags.value.trim(),
      billable: billableSelected,
    });
  });

  els.notes.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !els.btnStart.disabled) els.btnStart.click();
  });

  // ── running timer controls ─────────────────────────────

  els.btnPause.addEventListener('click', async () => {
    const timer = state.timer;
    if (!timer) return;
    const paused = Boolean(timer.paused_at);
    els.btnPause.disabled = true;
    ctx.clearMessage();
    try {
      const result = paused
        ? await ctx.client.resumeTimer()
        : await ctx.client.pauseTimer();
      const updated = result?.time_entry || result?.timer;
      if (updated) applyTimer(updated);
    } catch (error) {
      ctx.showMessage(error.message || 'Could not update timer.');
    } finally {
      els.btnPause.disabled = false;
    }
  });

  els.btnStop.addEventListener('click', async () => {
    if (!state.timer) return;
    els.btnStop.disabled = true;
    ctx.clearMessage();
    try {
      await ctx.client.stopTimer();
      state.timer = null;
      ctx.notifyBackground();
      render();
      ctx.refreshAll();
    } catch (error) {
      ctx.showMessage(error.message || messages.stopError);
    } finally {
      els.btnStop.disabled = false;
    }
  });

  els.btnDiscard.addEventListener('click', async () => {
    const timer = state.timer;
    if (!timer?.id) return;
    if (!discardArmed) {
      discardArmed = true;
      els.btnDiscard.classList.add('is-armed');
      els.btnDiscard.textContent = 'Discard?';
      clearTimeout(discardResetTimer);
      discardResetTimer = setTimeout(resetDiscardArm, 3500);
      return;
    }
    resetDiscardArm();
    els.btnDiscard.disabled = true;
    ctx.clearMessage();
    try {
      await ctx.client.stopTimer();
      await ctx.client.deleteTimeEntry(timer.id);
      state.timer = null;
      ctx.notifyBackground();
      render();
      ctx.showMessage(messages.timerDiscarded, 'success');
      ctx.refreshAll();
    } catch (error) {
      ctx.showMessage(error.message || 'Could not discard timer.');
    } finally {
      els.btnDiscard.disabled = false;
    }
  });

  // Live billable toggle on running timer
  els.runBillable.addEventListener('click', async () => {
    const timer = state.timer;
    if (!timer?.id) return;
    const next = timer.billable === false;
    timer.billable = next;
    renderRunning();
    try {
      await ctx.client.updateTimeEntry(timer.id, { billable: next });
      ctx.refreshInsights();
    } catch (error) {
      timer.billable = !next;
      renderRunning();
      ctx.showMessage(error.message || 'Could not update billable status.');
    }
  });

  // Backdate start time (-5m / -15m)
  async function backdateRunning(minutes) {
    const timer = state.timer;
    if (!timer?.id) return;
    const currentStartMs = Date.parse(timer.start_time_utc ?? timer.start_time);
    if (Number.isNaN(currentStartMs)) return;
    const earlier = new Date(currentStartMs - minutes * 60 * 1000);
    try {
      const result = await ctx.client.updateTimeEntry(timer.id, {
        start_time: earlier.toISOString(),
      });
      if (result?.time_entry) {
        state.timer = { ...timer, ...result.time_entry };
        ctx.notifyBackground();
        renderRunning();
        ctx.showMessage(`Moved start ${minutes}m earlier.`, 'success');
      }
    } catch (error) {
      ctx.showMessage(error.message || 'Could not adjust start time.');
    }
  }

  els.runBack5.addEventListener('click', () => void backdateRunning(5));
  els.runBack15.addEventListener('click', () => void backdateRunning(15));

  // Always-visible inline note on running timer (auto-saves on Enter or blur)
  async function saveRunningNote() {
    const timer = state.timer;
    if (!timer?.id) return;
    const next = els.runNoteInput.value.trim();
    const prev = decodeEntities(timer.notes || '').trim();
    if (next === prev) return;
    try {
      await ctx.client.updateTimeEntry(timer.id, { notes: next });
      state.timer = { ...timer, notes: next };
      els.runNoteSaved.classList.remove('hidden');
      clearTimeout(noteSavedTimer);
      noteSavedTimer = setTimeout(() => els.runNoteSaved.classList.add('hidden'), 1400);
    } catch (error) {
      ctx.showMessage(error.message || 'Could not save note.');
    }
  }

  els.runNoteInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      els.runNoteInput.blur();
    }
  });
  els.runNoteInput.addEventListener('blur', () => void saveRunningNote());

  // Running timer task switcher
  els.runTaskBtn.addEventListener('click', async () => {
    const timer = state.timer;
    if (!timer?.project_id) return;
    if (!els.runTaskMenu.classList.contains('hidden')) {
      closeRunTaskMenu();
      return;
    }
    const tasks = await loadTasks(timer.project_id);
    renderRunTaskMenu(timer, tasks);
  });

  function closeRunTaskMenu() {
    els.runTaskMenu.classList.add('hidden');
    els.runTaskMenu.innerHTML = '';
  }

  function renderRunTaskMenu(timer, tasks) {
    els.runTaskMenu.innerHTML = '';
    els.runTaskMenu.classList.remove('hidden');

    const search = document.createElement('div');
    search.className = 'field field-sm';
    search.innerHTML = '<input type="text" placeholder="Filter or create task…" aria-label="Filter or create task">';
    const input = search.querySelector('input');
    const list = document.createElement('div');
    els.runTaskMenu.append(search, list);

    const draw = (qRaw) => {
      const q = String(qRaw || '').trim().toLowerCase();
      const visible = q ? tasks.filter((t) => String(t.name).toLowerCase().includes(q)) : tasks;
      list.innerHTML = '';

      const addRow = (label, taskId, isCurrent, isCreate = false) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = isCreate ? 'result result-create' : 'result';
        btn.innerHTML = isCreate
          ? `${icons.plus}<span>Create task “${displayHtml(label)}”</span>`
          : `<span>${displayHtml(label)}</span>${isCurrent ? '<span class="r-client">✓</span>' : ''}`;
        btn.addEventListener('mousedown', async (event) => {
          event.preventDefault();
          try {
            let nextTaskId = taskId;
            let nextTaskName = label;
            if (isCreate) {
              const res = await ctx.client.createTask({ name: label, projectId: timer.project_id });
              const created = res?.task || res;
              nextTaskId = created?.id ?? null;
              nextTaskName = created?.name || label;
              if (nextTaskId) {
                const taskObj = { id: nextTaskId, name: nextTaskName, project_id: timer.project_id, status: 'todo' };
                taskCache.set(timer.project_id, [...(taskCache.get(timer.project_id) || []), taskObj]);
                state.allTasks = [...(state.allTasks || []), taskObj];
              }
            }
            const res = await ctx.client.updateTimeEntry(timer.id, { task_id: nextTaskId });
            state.timer = {
              ...timer,
              ...(res?.time_entry || {}),
              task_id: nextTaskId,
              task: nextTaskId ? nextTaskName : null,
            };
            closeRunTaskMenu();
            renderRunning();
            ctx.notifyBackground();
          } catch (error) {
            ctx.showMessage(error.message || 'Could not update task.');
          }
        });
        list.appendChild(btn);
      };

      addRow('No task', null, !timer.task_id);
      for (const t of visible) addRow(t.name, t.id, timer.task_id === t.id);
      if (q.length >= 2 && !tasks.some((t) => String(t.name).toLowerCase() === q)) {
        addRow(qRaw.trim(), null, false, true);
      }
    };

    input.addEventListener('input', () => draw(input.value));
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeRunTaskMenu();
    });
    draw('');
    input.focus();
  }

  // ── task menu (idle) ───────────────────────────────────

  els.selClear.addEventListener('click', clearSelection);

  els.selTask.addEventListener('click', async () => {
    const project = selectedProject();
    if (!project) return;
    if (!els.taskMenu.classList.contains('hidden')) {
      closeTaskMenu();
      return;
    }
    els.selTaskChevron.innerHTML = icons['chevron-down'];
    const tasks = await loadTasks(project.id);
    renderTaskMenu(project, tasks, '');
  });

  async function loadTasks(projectId) {
    if (taskCache.has(projectId)) return taskCache.get(projectId);
    const generation = ++taskLoadGeneration;
    try {
      const data = await ctx.client.getTasks({
        project_id: projectId,
        status: 'open',
        per_page: 200,
      });
      if (generation !== taskLoadGeneration) return taskCache.get(projectId) || [];
      const byId = new Map();
      for (const t of data?.tasks || []) {
        if (!t || t.id == null) continue;
        if (!t.status || CLOSED_TASK_STATUSES.has(t.status)) continue;
        if (!byId.has(t.id)) byId.set(t.id, t);
      }
      const tasks = Array.from(byId.values()).sort((a, b) =>
        String(a.name).localeCompare(String(b.name))
      );
      taskCache.set(projectId, tasks);
      return tasks;
    } catch (error) {
      console.warn('Failed to load tasks', error);
      return [];
    }
  }

  function renderTaskMenu(project, tasks, filter) {
    els.taskMenu.innerHTML = '';
    els.taskMenu.classList.remove('hidden');

    const search = document.createElement('div');
    search.className = 'field field-sm';
    search.innerHTML = '<input type="text" placeholder="Filter or create task…" aria-label="Filter or create task">';
    const searchInput = search.querySelector('input');
    searchInput.addEventListener('input', () => {
      renderTaskList(project, tasks, searchInput.value);
    });
    searchInput.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        void createTaskIfMissing(project, tasks, searchInput.value);
      }
      if (event.key === 'Escape') closeTaskMenu();
    });
    els.taskMenu.appendChild(search);

    const list = document.createElement('div');
    list.setAttribute('role', 'listbox');
    els.taskMenu.appendChild(list);
    els.taskMenu._list = list;

    renderTaskList(project, tasks, filter);
    searchInput.focus();
  }

  function renderTaskList(project, tasks, filter) {
    const list = els.taskMenu._list;
    if (!list) return;
    const q = String(filter || '').trim().toLowerCase();
    const visible = q ? tasks.filter((t) => String(t.name).toLowerCase().includes(q)) : tasks;

    list.innerHTML = '';
    const none = document.createElement('button');
    none.type = 'button';
    none.className = 'result';
    none.innerHTML = `<span>No task</span>${state.selected.taskId == null ? '<span class="r-client">✓</span>' : ''}`;
    none.addEventListener('mousedown', (event) => {
      event.preventDefault();
      state.selected.taskId = null;
      closeTaskMenu();
      renderSelection();
    });
    list.appendChild(none);

    for (const t of visible) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'result';
      const selected = state.selected.taskId === t.id;
      const status = t.status && t.status !== 'todo' ? ` (${t.status})` : '';
      row.innerHTML = `<span>${displayHtml(t.name)}${displayHtml(status)}</span>${selected ? '<span class="r-client">✓</span>' : ''}`;
      row.addEventListener('mousedown', (event) => {
        event.preventDefault();
        state.selected.taskId = t.id;
        closeTaskMenu();
        renderSelection();
      });
      list.appendChild(row);
    }

    const exact = tasks.some((t) => String(t.name).toLowerCase() === q);
    if (q.length >= 2 && !exact) {
      const create = document.createElement('button');
      create.type = 'button';
      create.className = 'result result-create';
      create.innerHTML = `${icons.plus}<span>Create task “${displayHtml(filter.trim())}”</span>`;
      create.addEventListener('mousedown', (event) => {
        event.preventDefault();
        void createTask(project, filter.trim());
      });
      list.appendChild(create);
    }
  }

  async function createTaskIfMissing(project, tasks, value) {
    const q = String(value || '').trim();
    if (q.length < 2) return;
    const exact = tasks.find((t) => String(t.name).toLowerCase() === q.toLowerCase());
    if (exact) {
      state.selected.taskId = exact.id;
      closeTaskMenu();
      renderSelection();
      return;
    }
    await createTask(project, q);
  }

  async function createTask(project, name) {
    try {
      const result = await ctx.client.createTask({ name, projectId: project.id });
      const created = result?.task || result;
      const task = created?.id
        ? { id: created.id, name: created.name || name, project_id: project.id, status: created.status || 'todo' }
        : null;
      if (task) {
        taskCache.set(project.id, [...(taskCache.get(project.id) || []), task]);
        state.allTasks = [...(state.allTasks || []), task];
        state.selected.taskId = task.id;
      }
      closeTaskMenu();
      renderSelection();
      ctx.showMessage(messages.taskCreated, 'success');
    } catch (error) {
      ctx.showMessage(error.message || messages.taskCreateError);
    }
  }

  function closeTaskMenu() {
    els.taskMenu.classList.add('hidden');
    els.taskMenu.innerHTML = '';
    els.selTaskChevron.innerHTML = icons['chevron-right'];
  }

  // ── inline quick-create project (+ optional new client) ─

  function openCreateProjectSheet(initialName = '') {
    els.cpName.value = initialName;
    els.cpNewClientWrap.classList.add('hidden');
    els.cpNewClientName.value = '';
    els.cpClient.innerHTML = '';

    const clients = state.clients || [];
    const noneOpt = document.createElement('option');
    noneOpt.value = '';
    noneOpt.textContent = clients.length ? 'Select client…' : 'No clients yet';
    els.cpClient.appendChild(noneOpt);
    for (const c of clients) {
      const opt = document.createElement('option');
      opt.value = String(c.id);
      opt.textContent = decodeEntities(c.name);
      els.cpClient.appendChild(opt);
    }
    if (clients.length === 1) els.cpClient.value = String(clients[0].id);

    els.createCard.classList.remove('hidden');
    els.cpName.focus();
  }

  function closeCreateProjectSheet() {
    els.createCard.classList.add('hidden');
  }

  els.cpClose.addEventListener('click', closeCreateProjectSheet);
  els.cpCancel.addEventListener('click', closeCreateProjectSheet);
  els.cpNewClientToggle.addEventListener('click', () => {
    const showing = els.cpNewClientWrap.classList.toggle('hidden');
    if (!showing) els.cpNewClientName.focus();
  });

  els.cpSave.addEventListener('click', async () => {
    const name = els.cpName.value.trim();
    if (!name) {
      els.cpName.focus();
      return;
    }
    els.cpSave.disabled = true;
    ctx.clearMessage();
    try {
      let clientId = els.cpClient.value ? Number(els.cpClient.value) : null;
      const newClientName = !els.cpNewClientWrap.classList.contains('hidden')
        ? els.cpNewClientName.value.trim()
        : '';
      if (newClientName) {
        const cRes = await ctx.client.createClient({ name: newClientName });
        const createdClient = cRes?.client || cRes;
        clientId = createdClient?.id ?? clientId;
      }

      const result = await ctx.client.createProject({ name, clientId });
      const created = result?.project || result;
      closeCreateProjectSheet();
      ctx.showMessage(messages.projectCreated, 'success');
      await ctx.loadDirectory();
      const project = state.projects.find((p) => p.id === created?.id);
      if (project) selectProject(project);
      else if (created?.id) selectProject({ id: created.id, name: created.name || name, client_id: clientId });
    } catch (error) {
      ctx.showMessage(error.message || messages.projectCreateError);
    } finally {
      els.cpSave.disabled = false;
    }
  });

  // ── unified project + task search ──────────────────────

  searchHandle = createProjectSearch({
    wrapEl: el('search-wrap'),
    input: els.searchInput,
    listEl: el('search-results'),
    getProjects: () => state.projects,
    getTasks: () => state.allTasks || [],
    onSelect: (project) => selectProject(project),
    onSelectTask: (project, task) => selectProject(project, task),
    onInstantStart: ({ project, task }) => {
      selectProject(project, task);
      void startTracking({
        projectId: project.id,
        taskId: task?.id ?? null,
        notes: els.notes.value.trim(),
        billable: project.billable !== false,
      });
    },
    onCreate: (name) => openCreateProjectSheet(name),
  });

  // ── tick ───────────────────────────────────────────────

  setInterval(() => {
    if (state.timer && !els.viewRunning.classList.contains('hidden')) updateClock();
  }, 1000);

  return {
    render,
    renderIdle,
    selectProject,
    applyTimer,
    startTracking,
    renderNoteSuggestions,
  };
}
