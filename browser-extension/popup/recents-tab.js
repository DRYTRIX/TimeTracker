/**
 * Recents tab: recent entries grouped by day (with daily totals),
 * 1-click resume/switch, and inline quick-edit / delete.
 */

import {
  colorForProject,
  entryDurationSeconds,
  formatClock,
  formatDurationShort,
  formatTimeOf,
  groupEntriesByDay,
} from '../lib/format.js';
import { icons } from '../lib/icons.js';
import { messages } from '../lib/messages.js';
import { decodeEntities } from './text.js';

const el = (id) => document.getElementById(id);

export function initRecentsTab(ctx) {
  const els = {
    list: el('recents-list'),
    historyBtn: el('btn-history'),
    historyArrow: el('history-arrow'),
  };

  let expandedId = null;

  els.historyArrow.innerHTML = icons['arrow-up-right'];
  els.historyBtn.addEventListener('click', () => {
    const url = ctx.state.serverUrl;
    if (url) chrome.tabs.create({ url });
  });

  function render() {
    const entries = ctx.state.recentEntries || [];
    if (!entries.length) {
      els.list.innerHTML = '<div class="card"><p class="block-sub">No entries in the last 7 days.</p></div>';
      return;
    }

    els.list.innerHTML = '';
    for (const group of groupEntriesByDay(entries)) {
      const card = document.createElement('div');
      card.className = 'card';

      const head = document.createElement('div');
      head.className = 'group-h';
      const label = document.createElement('span');
      label.textContent = group.label;
      const total = document.createElement('span');
      total.className = 'group-total';
      total.textContent = group.totalSeconds > 0 ? formatDurationShort(group.totalSeconds) : '';
      head.append(label, total);
      card.appendChild(head);

      for (const entry of group.entries) {
        card.appendChild(renderEntry(entry));
      }
      els.list.appendChild(card);
    }
  }

  function renderEntry(entry) {
    const wrap = document.createElement('div');
    wrap.className = 'entry-wrap';

    const row = document.createElement('div');
    row.className = 'entry';

    const dot = document.createElement('span');
    dot.className = 'pdot';
    dot.style.background = colorForProject(entry.project_id);
    row.appendChild(dot);

    const main = document.createElement('div');
    main.className = 'entry-main';
    main.title = 'Click to edit';

    const name = document.createElement('strong');
    name.textContent = decodeEntities(entry.project || entry.client || `Project #${entry.project_id ?? ''}`);

    const range = entry.is_active
      ? `${formatTimeOf(entry.start_time_utc ?? entry.start_time)}–now`
      : `${formatTimeOf(entry.start_time_utc ?? entry.start_time)}–${formatTimeOf(entry.end_time_utc ?? entry.end_time)}`;
    const subParts = [entry.task, range];
    if (entry.billable === false) subParts.push('non-billable');
    const subEl = document.createElement('span');
    subEl.textContent = decodeEntities(subParts.filter(Boolean).join(' · '));
    main.append(name, subEl);

    if (entry.notes) {
      const noteEl = document.createElement('span');
      noteEl.className = 'entry-note';
      noteEl.textContent = decodeEntities(entry.notes);
      main.appendChild(noteEl);
    }

    main.addEventListener('click', () => {
      expandedId = expandedId === entry.id ? null : entry.id;
      render();
    });
    row.appendChild(main);

    const side = document.createElement('div');
    side.className = 'entry-side';
    const duration = document.createElement('strong');
    duration.textContent = formatClock(entryDurationSeconds(entry));
    side.appendChild(duration);

    if (!entry.is_active) {
      const again = document.createElement('button');
      again.type = 'button';
      again.className = 'iconbtn';
      again.innerHTML = icons['rotate-ccw'];
      again.setAttribute(
        'aria-label',
        `Track again: ${entry.project || entry.client || 'entry'}`
      );
      again.title = ctx.state.timer ? 'Switch timer to this task' : 'Track again';
      again.addEventListener('click', () => {
        void ctx.startTracking({
          projectId: entry.project_id,
          clientId: entry.client_id ?? null,
          taskId: entry.task_id ?? null,
          notes: entry.notes || '',
          billable: entry.billable,
          switchIfRunning: true,
        });
        ctx.switchTab('timer');
      });
      side.appendChild(again);
    }

    row.appendChild(side);
    wrap.appendChild(row);

    if (expandedId === entry.id) {
      wrap.appendChild(renderInlineEditor(entry));
    }

    return wrap;
  }

  function renderInlineEditor(entry) {
    const ed = document.createElement('div');
    ed.className = 'entry-editor';

    const noteField = document.createElement('div');
    noteField.className = 'field field-sm';
    const noteInput = document.createElement('input');
    noteInput.type = 'text';
    noteInput.value = decodeEntities(entry.notes || '');
    noteInput.placeholder = 'Note…';
    noteInput.maxLength = 500;
    noteField.appendChild(noteInput);

    let billable = entry.billable !== false;
    let deleteArmed = false;

    const actions = document.createElement('div');
    actions.className = 'entry-editor-row';

    const billBtn = document.createElement('button');
    billBtn.type = 'button';
    billBtn.className = `pill-toggle${billable ? ' is-on' : ''}`;
    billBtn.innerHTML = `<span class="pill-icon">${icons.dollar}</span><span>Billable</span>`;
    billBtn.addEventListener('click', () => {
      billable = !billable;
      billBtn.classList.toggle('is-on', billable);
    });

    const saveBtn = document.createElement('button');
    saveBtn.type = 'button';
    saveBtn.className = 'btn btn-accent btn-sm';
    saveBtn.textContent = 'Save';
    saveBtn.addEventListener('click', async () => {
      saveBtn.disabled = true;
      try {
        await ctx.client.updateTimeEntry(entry.id, {
          notes: noteInput.value.trim(),
          billable,
        });
        expandedId = null;
        ctx.showMessage(messages.entryUpdated, 'success');
        ctx.refreshAll();
      } catch (error) {
        ctx.showMessage(error.message || 'Could not update entry.');
      } finally {
        saveBtn.disabled = false;
      }
    });

    actions.append(billBtn, saveBtn);

    if (!entry.is_active) {
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn-discard btn-sm';
      delBtn.innerHTML = icons.trash;
      delBtn.title = 'Delete entry';
      delBtn.addEventListener('click', async () => {
        if (!deleteArmed) {
          deleteArmed = true;
          delBtn.classList.add('is-armed');
          delBtn.textContent = 'Delete?';
          return;
        }
        delBtn.disabled = true;
        try {
          await ctx.client.deleteTimeEntry(entry.id);
          expandedId = null;
          ctx.showMessage(messages.entryDeleted, 'success');
          ctx.refreshAll();
        } catch (error) {
          ctx.showMessage(error.message || 'Could not delete entry.');
        } finally {
          delBtn.disabled = false;
        }
      });
      actions.appendChild(delBtn);
    }

    noteInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') saveBtn.click();
      if (e.key === 'Escape') {
        expandedId = null;
        render();
      }
    });

    ed.append(noteField, actions);
    return ed;
  }

  return { render };
}
