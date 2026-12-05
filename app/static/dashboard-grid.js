/**
 * Freeform main dashboard layout via GridStack.
 * Customize → edit mode (drag/resize); Save posts /dashboard/preferences.
 */
(function () {
  'use strict';

  var EDIT_MQ = window.matchMedia('(min-width: 1024px)');
  var grid = null;
  var editing = false;
  var dirty = false;
  var prefsUrl = null;
  var labels = {};
  var minSizes = {};
  var defaultGrid = [];
  var allWidgetIds = [];
  // Live Element prototypes for re-adding widgets (never HTML strings — avoids XSS sinks).
  var hiddenTemplates = {};
  var snapshotLayout = null;
  var sessionAdded = [];
  var sessionRemoved = [];
  var reflowTimer = null;
  var emptyItems = [];
  var contentObserver = null;

  function cloneWidget(el) {
    if (!el) return null;
    var copy = el.cloneNode(true);
    delete copy.gridstackNode;
    return copy;
  }

  function rememberTemplate(id, el) {
    if (!id || !el || hiddenTemplates[id]) return;
    hiddenTemplates[id] = cloneWidget(el);
  }

  function takeTemplate(id) {
    var proto = hiddenTemplates[id];
    return proto ? cloneWidget(proto) : null;
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function t(el, attr, fallback) {
    if (!el) return fallback;
    return el.getAttribute(attr) || fallback;
  }

  function reflowCharts() {
    try {
      if (typeof Chart === 'undefined') return;
      ['dashboardTimeByProjectChart', 'weekComparisonChart'].forEach(function (id) {
        var canvas = document.getElementById(id);
        if (!canvas) return;
        var inst = typeof Chart.getChart === 'function' ? Chart.getChart(canvas) : null;
        if (inst && typeof inst.resize === 'function') inst.resize();
      });
      window.dispatchEvent(new Event('resize'));
    } catch (_) {
      /* ignore */
    }
  }

  function scheduleReflow() {
    if (reflowTimer) window.clearTimeout(reflowTimer);
    reflowTimer = window.setTimeout(function () {
      reflowTimer = null;
      reflowCharts();
      fitAll();
    }, 80);
  }

  function fitItem(el) {
    if (!grid || !el || !el.gridstackNode) return;
    try {
      grid.resizeToContent(el);
    } catch (_) {
      /* ignore */
    }
  }

  function fitAll() {
    if (!grid) return;
    grid.getGridItems().forEach(fitItem);
  }

  function observeContent() {
    if (typeof ResizeObserver === 'undefined' || !grid) return;
    if (contentObserver) contentObserver.disconnect();
    var pending = new Set();
    var frame = null;
    contentObserver = new ResizeObserver(function (entries) {
      entries.forEach(function (entry) {
        var item = entry.target.closest('.grid-stack-item');
        if (item) pending.add(item);
      });
      if (frame) return;
      frame = window.requestAnimationFrame(function () {
        frame = null;
        pending.forEach(fitItem);
        pending.clear();
      });
    });
    grid.getGridItems().forEach(function (item) {
      var inner = item.querySelector('.dashboard-grid-inner');
      if (inner) contentObserver.observe(inner);
    });
  }

  function detachEmptyItems(root) {
    emptyItems = [];
    root.querySelectorAll(':scope > .grid-stack-item[data-grid-empty="1"]').forEach(function (el) {
      emptyItems.push(el);
      el.remove();
    });
  }

  function attachEmptyItems() {
    if (!grid || !emptyItems.length) return;
    emptyItems.forEach(function (el) {
      if (!el) return;
      delete el.gridstackNode;
      // Park at the bottom; compaction pulls it up under the existing cards.
      el.setAttribute('gs-y', '100000');
      grid.el.appendChild(el);
      grid.makeWidget(el);
      var inner = el.querySelector('.dashboard-grid-inner');
      if (contentObserver && inner) contentObserver.observe(inner);
    });
  }

  function setPollingPaused(paused) {
    try {
      window.__TT_DASHBOARD_EDITING = !!paused;
    } catch (_) {
      /* ignore */
    }
  }

  function collectGrid() {
    if (!grid) return [];
    return grid.save(false).map(function (n) {
      return {
        id: n.id,
        x: n.x || 0,
        y: n.y || 0,
        w: n.w || 1,
        h: n.h || 1,
      };
    });
  }

  function postPrefs(body) {
    return fetch(prefsUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': csrfToken(),
      },
      body: JSON.stringify(body),
    }).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok) throw new Error(data.error || 'Save failed');
        return data;
      });
    });
  }

  function showEditBar(show) {
    var bar = document.getElementById('dashboard-grid-edit-bar');
    if (!bar) return;
    bar.classList.toggle('hidden', !show);
    bar.setAttribute('aria-hidden', show ? 'false' : 'true');
    document.body.classList.toggle('dashboard-layout-editing', !!show);
  }

  function showNarrowHint(show) {
    var hint = document.getElementById('dashboard-grid-narrow-hint');
    if (!hint) return;
    hint.classList.toggle('hidden', !show);
  }

  function setError(msg) {
    var errorEl = document.getElementById('dashboard-grid-edit-error');
    if (!errorEl) return;
    if (!msg) {
      errorEl.classList.add('hidden');
      errorEl.textContent = '';
      return;
    }
    errorEl.textContent = msg;
    errorEl.classList.remove('hidden');
  }

  function setCustomizeButtonEditing(isEditing) {
    var btn = document.getElementById('dashboard-customize-btn');
    if (!btn) return;
    btn.setAttribute('aria-pressed', isEditing ? 'true' : 'false');
    btn.classList.toggle('ring-2', !!isEditing);
    btn.classList.toggle('ring-primary/40', !!isEditing);
    btn.classList.toggle('border-primary', !!isEditing);
    var label = btn.querySelector('.dashboard-customize-label');
    if (label) {
      label.textContent = isEditing
        ? t(btn, 'data-label-editing', 'Editing…')
        : t(btn, 'data-label-idle', 'Customize layout');
    }
  }

  function markDirty() {
    dirty = true;
    var saveBtn = document.getElementById('dashboard-grid-save');
    if (saveBtn) saveBtn.classList.add('is-dirty');
  }

  function clearDirty() {
    dirty = false;
    var saveBtn = document.getElementById('dashboard-grid-save');
    if (saveBtn) saveBtn.classList.remove('is-dirty');
  }

  function updateAddWidgetPanel() {
    var panel = document.getElementById('dashboard-add-widget-list');
    if (!panel || !grid) return;
    var present = {};
    collectGrid().forEach(function (g) {
      present[g.id] = true;
    });
    panel.replaceChildren();
    var any = false;
    allWidgetIds.forEach(function (id) {
      if (present[id]) return;
      any = true;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className =
        'dashboard-add-widget-btn group flex w-full items-center gap-2 text-left px-3 py-2.5 rounded-lg border border-border-light dark:border-border-dark bg-card-light dark:bg-card-dark hover:border-primary/40 hover:bg-primary/5 transition-colors text-sm text-text-light dark:text-text-dark';
      btn.setAttribute('data-widget-id', id);
      var icon = document.createElement('i');
      icon.className = 'fas fa-plus text-xs text-primary opacity-70 group-hover:opacity-100';
      icon.setAttribute('aria-hidden', 'true');
      var span = document.createElement('span');
      span.textContent = labels[id] || id;
      btn.appendChild(icon);
      btn.appendChild(span);
      panel.appendChild(btn);
    });
    if (!any) {
      var empty = document.createElement('p');
      empty.className = 'text-sm text-text-muted-light dark:text-text-muted-dark px-1 py-2';
      empty.textContent = panel.getAttribute('data-empty-msg') || 'All widgets are on the dashboard.';
      panel.appendChild(empty);
    }
    var badge = document.getElementById('dashboard-grid-add-count');
    if (badge) {
      var n = allWidgetIds.filter(function (id) {
        return !present[id];
      }).length;
      badge.textContent = String(n);
      badge.classList.toggle('hidden', n === 0);
    }
  }

  function enterEditMode() {
    if (!grid) return;
    if (!EDIT_MQ.matches) {
      showNarrowHint(true);
      return;
    }
    showNarrowHint(false);
    editing = true;
    clearDirty();
    setPollingPaused(true);
    snapshotLayout = collectGrid();
    sessionAdded = [];
    sessionRemoved = [];
    var root = document.getElementById('dashboard-grid');
    if (root) root.setAttribute('data-edit', '1');
    grid.setStatic(false);
    grid.enableMove(true);
    grid.enableResize(true);
    attachEmptyItems();
    showEditBar(true);
    setCustomizeButtonEditing(true);
    setError('');
    updateAddWidgetPanel();
    var addPanel = document.getElementById('dashboard-add-widget-panel');
    if (addPanel) addPanel.classList.add('hidden');
    scheduleReflow();
  }

  function findItem(id) {
    return grid.getGridItems().find(function (el) {
      return el.gridstackNode && el.gridstackNode.id === id;
    });
  }

  // Put live elements back rather than re-rendering HTML, so charts and widget state survive.
  function restoreSnapshot() {
    if (!grid || !snapshotLayout) return;
    grid.batchUpdate();
    sessionAdded.forEach(function (el) {
      if (el.gridstackNode) grid.removeWidget(el, true, false);
    });
    sessionRemoved.forEach(function (el) {
      delete el.gridstackNode;
      grid.el.appendChild(el);
      grid.makeWidget(el);
    });
    grid.getGridItems().forEach(function (el) {
      if (el.getAttribute('data-grid-empty') === '1') grid.removeWidget(el, true, false);
    });
    grid.batchUpdate(false);
    grid.load(snapshotLayout, false);
    sessionAdded = [];
    sessionRemoved = [];
    snapshotLayout = null;
    observeContent();
  }

  function exitEditMode(opts) {
    opts = opts || {};
    editing = false;
    clearDirty();
    setPollingPaused(false);
    var root = document.getElementById('dashboard-grid');
    if (root) root.setAttribute('data-edit', '0');
    showEditBar(false);
    showNarrowHint(false);
    setCustomizeButtonEditing(false);
    setError('');
    var addPanel = document.getElementById('dashboard-add-widget-panel');
    if (addPanel) addPanel.classList.add('hidden');
    var addToggle = document.getElementById('dashboard-grid-add-toggle');
    if (addToggle) addToggle.setAttribute('aria-expanded', 'false');
    if (opts.restore) restoreSnapshot();
    if (grid) grid.setStatic(true);
    scheduleReflow();
  }

  function addWidget(id) {
    if (!grid || !id) return;
    var item = null;
    var reusedIdx = sessionRemoved.findIndex(function (el) {
      return el.getAttribute('gs-id') === id;
    });
    if (reusedIdx >= 0) {
      item = sessionRemoved.splice(reusedIdx, 1)[0];
    } else {
      item = takeTemplate(id);
      if (item) sessionAdded.push(item);
    }
    if (!item) return;
    delete item.gridstackNode;
    var mins = minSizes[id] || { minW: 3 };
    var def = defaultGrid.find(function (g) {
      return g.id === id;
    });
    item.removeAttribute('gs-x');
    item.setAttribute('gs-y', '100000');
    item.setAttribute('gs-w', String(def ? def.w : Math.max(mins.minW, 4)));
    item.setAttribute('gs-h', '1');
    grid.el.appendChild(item);
    grid.makeWidget(item);
    var inner = item.querySelector('.dashboard-grid-inner');
    if (contentObserver && inner) contentObserver.observe(inner);
    fitItem(item);
    item.scrollIntoView({ behavior: 'smooth', block: 'center' });
    markDirty();
    updateAddWidgetPanel();
    scheduleReflow();
    var addPanel = document.getElementById('dashboard-add-widget-panel');
    if (addPanel) addPanel.classList.add('hidden');
  }

  function removeWidget(id) {
    if (!grid) return;
    var el = findItem(id);
    if (!el) return;
    rememberTemplate(id, el);
    var addedIdx = sessionAdded.indexOf(el);
    grid.removeWidget(el, false, false);
    el.remove();
    if (addedIdx >= 0) {
      sessionAdded.splice(addedIdx, 1);
    } else {
      sessionRemoved.push(el);
    }
    markDirty();
    updateAddWidgetPanel();
    scheduleReflow();
  }

  function initGrid() {
    var el = document.getElementById('dashboard-grid');
    if (!el || typeof GridStack === 'undefined') return;

    var cfgEl = document.getElementById('dashboard-grid-config');
    if (cfgEl && !prefsUrl) {
      try {
        var cfg = JSON.parse(cfgEl.textContent || '{}');
        prefsUrl = cfg.prefsUrl;
        labels = cfg.labels || {};
        minSizes = cfg.minSizes || {};
        defaultGrid = cfg.defaultGrid || [];
        allWidgetIds = cfg.allWidgetIds || [];
      } catch (_) {
        /* ignore */
      }
    }

    var store = document.getElementById('dashboard-hidden-widget-templates');
    if (store) {
      store.querySelectorAll('[data-widget-template]').forEach(function (node) {
        var id = node.getAttribute('data-widget-template');
        var item = node.querySelector('.grid-stack-item');
        if (id && item) rememberTemplate(id, item);
      });
    }

    detachEmptyItems(el);

    // Small rows so content-fitted heights don't leave visible slack.
    grid = GridStack.init(
      {
        column: 12,
        margin: 8,
        cellHeight: 8,
        float: false,
        staticGrid: true,
        animate: true,
        sizeToContent: true,
        columnOpts: { breakpoints: [{ w: 768, c: 1 }] },
        draggable: {
          handle: '.dashboard-grid-drag-handle',
          scroll: true,
          cancel: 'button,a,input,textarea,select,label',
        },
        resizable: { handles: 'e,w' },
        alwaysShowResizeHandle: true,
      },
      el
    );
    observeContent();

    // Height changes come from content fitting, so only user gestures count as edits.
    grid.on('resizestop dragstop', function () {
      if (editing) markDirty();
      scheduleReflow();
    });

    // After fonts/charts settle, fit heights once more
    window.setTimeout(scheduleReflow, 200);
    window.setTimeout(scheduleReflow, 800);
  }

  function bindUi() {
    var customizeBtn = document.getElementById('dashboard-customize-btn');
    if (customizeBtn) {
      customizeBtn.addEventListener('click', function () {
        if (editing) {
          // Second click focuses save bar rather than no-op
          var bar = document.getElementById('dashboard-grid-edit-bar');
          if (bar) bar.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          return;
        }
        enterEditMode();
      });
    }

    var saveBtn = document.getElementById('dashboard-grid-save');
    var cancelBtn = document.getElementById('dashboard-grid-cancel');
    var resetBtn = document.getElementById('dashboard-grid-reset');
    var addToggle = document.getElementById('dashboard-grid-add-toggle');
    var addPanel = document.getElementById('dashboard-add-widget-panel');
    var addList = document.getElementById('dashboard-add-widget-list');

    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        var g = collectGrid();
        if (!g.length) {
          setError(t(saveBtn, 'data-empty-error', 'Select at least one widget.'));
          return;
        }
        setError('');
        saveBtn.disabled = true;
        var orig = saveBtn.innerHTML;
        saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin mr-1" aria-hidden="true"></i>' + t(saveBtn, 'data-saving-label', 'Saving…');
        postPrefs({ grid: g })
          .then(function () {
            clearDirty();
            window.location.reload();
          })
          .catch(function (err) {
            setError(err.message || 'Failed to save.');
            saveBtn.disabled = false;
            saveBtn.innerHTML = orig;
          });
      });
    }

    if (cancelBtn) {
      cancelBtn.addEventListener('click', function () {
        if (dirty) {
          var msg = t(cancelBtn, 'data-grid-confirm', 'Discard layout changes?');
          if (!window.confirm(msg)) return;
        }
        exitEditMode({ restore: true });
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        var msg = t(resetBtn, 'data-grid-confirm', 'Reset dashboard layout to defaults?');
        if (!window.confirm(msg)) return;
        resetBtn.disabled = true;
        postPrefs({ reset: true })
          .then(function () {
            window.location.reload();
          })
          .catch(function (err) {
            setError(err.message || 'Failed to reset.');
            resetBtn.disabled = false;
          });
      });
    }

    if (addToggle && addPanel) {
      addToggle.addEventListener('click', function () {
        var open = addPanel.classList.toggle('hidden') === false;
        addToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) updateAddWidgetPanel();
      });
    }

    if (addList) {
      addList.addEventListener('click', function (e) {
        var btn = e.target.closest('.dashboard-add-widget-btn');
        if (!btn) return;
        addWidget(btn.getAttribute('data-widget-id'));
      });
    }

    document.addEventListener('click', function (e) {
      var rm = e.target.closest('.dashboard-grid-remove');
      if (rm && editing) {
        e.preventDefault();
        var id = rm.getAttribute('data-widget-id');
        if (id) removeWidget(id);
        return;
      }
      if (
        editing &&
        addPanel &&
        !addPanel.classList.contains('hidden') &&
        !e.target.closest('#dashboard-add-widget-panel') &&
        !e.target.closest('#dashboard-grid-add-toggle')
      ) {
        addPanel.classList.add('hidden');
        if (addToggle) addToggle.setAttribute('aria-expanded', 'false');
      }
    });

    document.addEventListener('keydown', function (e) {
      if (!editing) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        if (dirty) {
          var cancel = document.getElementById('dashboard-grid-cancel');
          var msg = t(cancel, 'data-grid-confirm', 'Discard layout changes?');
          if (!window.confirm(msg)) return;
        }
        exitEditMode({ restore: true });
      } else if ((e.key === 's' || e.key === 'S') && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        if (saveBtn && !saveBtn.disabled) saveBtn.click();
      }
    });

    EDIT_MQ.addEventListener('change', function () {
      if (editing && !EDIT_MQ.matches) {
        showNarrowHint(true);
        if (grid) grid.setStatic(true);
      } else if (editing && EDIT_MQ.matches) {
        showNarrowHint(false);
        if (grid) {
          grid.setStatic(false);
          grid.enableMove(true);
          grid.enableResize(true);
        }
      }
    });
  }

  function boot() {
    initGrid();
    bindUi();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
