/**
 * Unified project + task search: filters projects (by name/client) AND open tasks,
 * keyboard navigable, with Shift+Enter instant-start and inline "Create project".
 */

import { colorForProject } from '../lib/format.js';
import { displayHtml } from './text.js';
import { icons } from '../lib/icons.js';

export function createProjectSearch({
  wrapEl,
  input,
  listEl,
  getProjects,
  getTasks,
  onSelect,
  onSelectTask,
  onInstantStart,
  onCreate,
}) {
  let open = false;
  let items = [];
  let activeIndex = -1;
  let query = '';

  function currentProjects() {
    return typeof getProjects === 'function' ? getProjects() : [];
  }

  function currentTasks() {
    return typeof getTasks === 'function' ? getTasks() : [];
  }

  function close() {
    open = false;
    activeIndex = -1;
    listEl.classList.add('hidden');
    listEl.innerHTML = '';
  }

  function buildMatches() {
    const q = query.trim().toLowerCase();
    const projects = currentProjects();
    const projectMap = new Map(projects.map((p) => [p.id, p]));

    const matchedProjects = !q
      ? projects.slice(0, 6)
      : projects
          .filter((p) => `${p.name} ${p.clientName || ''}`.toLowerCase().includes(q))
          .slice(0, 5);

    const matchedTasks = !q
      ? []
      : currentTasks()
          .filter((t) => {
            const proj = projectMap.get(t.project_id);
            const haystack = `${t.name} ${proj?.name || ''} ${proj?.clientName || ''}`.toLowerCase();
            return haystack.includes(q);
          })
          .slice(0, 4)
          .map((t) => ({
            __task: true,
            task: t,
            project: projectMap.get(t.project_id) || null,
          }))
          .filter((entry) => entry.project);

    return { matchedProjects, matchedTasks };
  }

  function render() {
    const { matchedProjects, matchedTasks } = buildMatches();
    const q = query.trim();
    const exact = q
      ? currentProjects().some((p) => p.name.toLowerCase() === q.toLowerCase())
      : true;
    const canCreate = q.length >= 2 && !exact;

    items = [...matchedProjects, ...matchedTasks];
    if (canCreate) items.push({ __create: true, name: q });

    listEl.innerHTML = '';
    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'result-empty';
      empty.textContent = 'No projects or tasks match';
      listEl.appendChild(empty);
    }

    let renderedTaskHeader = false;
    items.forEach((item, index) => {
      if (item.__task && !renderedTaskHeader) {
        renderedTaskHeader = true;
        const header = document.createElement('div');
        header.className = 'result-section';
        header.textContent = 'Tasks';
        listEl.appendChild(header);
      }

      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'result';
      row.setAttribute('role', 'option');
      if (index === activeIndex) row.classList.add('is-active');

      if (item.__create) {
        row.classList.add('result-create');
        row.innerHTML = `${icons.plus}<span>Create project “${displayHtml(item.name)}”</span>`;
      } else if (item.__task) {
        const dot = `<span class="pdot" style="background:${colorForProject(item.project.id)}"></span>`;
        row.innerHTML =
          `${dot}<span>${displayHtml(item.task.name)}</span>` +
          `<span class="result-sub">${displayHtml(item.project.name)}</span>`;
      } else {
        const dot = `<span class="pdot" style="background:${colorForProject(item.id)}"></span>`;
        const star = item.favorite ? `<span class="r-star">${icons['star-filled']}</span>` : '';
        const client = item.clientName
          ? `<span class="r-client">${displayHtml(item.clientName)}</span>`
          : '';
        row.innerHTML = `${dot}<span>${displayHtml(item.name)}</span>${star}${client}`;
      }

      row.addEventListener('mousedown', (event) => {
        event.preventDefault();
        pick(index, { instant: event.shiftKey });
      });
      listEl.appendChild(row);
    });

    open = true;
    listEl.classList.remove('hidden');
  }

  function pick(index, { instant = false } = {}) {
    const item = items[index];
    if (!item) return;
    close();
    input.value = '';
    query = '';
    if (item.__create) {
      onCreate?.(item.name);
    } else if (item.__task) {
      if (instant && onInstantStart) onInstantStart({ project: item.project, task: item.task });
      else onSelectTask?.(item.project, item.task);
    } else if (instant && onInstantStart) {
      onInstantStart({ project: item, task: null });
    } else {
      onSelect?.(item);
    }
  }

  function move(delta) {
    if (!items.length) return;
    activeIndex = (activeIndex + delta + items.length) % items.length;
    render();
  }

  input.addEventListener('input', () => {
    query = input.value;
    activeIndex = -1;
    render();
  });

  input.addEventListener('focus', () => render());

  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (!open) render();
      else move(1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      move(-1);
    } else if (event.key === 'Enter') {
      if (open && items.length) {
        event.preventDefault();
        pick(activeIndex >= 0 ? activeIndex : 0, { instant: event.shiftKey });
      }
    } else if (event.key === 'Escape') {
      close();
      input.blur();
    }
  });

  input.addEventListener('blur', () => {
    setTimeout(() => {
      if (!listEl.matches(':hover')) close();
    }, 120);
  });

  return { close };
}
