/**
 * Floating Timer Bar - Persistent mini-timer visible on all pages
 * One-click start/stop without navigating away from the current page when possible
 */
(function () {
    'use strict';

    const POLL_INTERVAL_MS = 30000;
    const FOCUS_REFETCH_THROTTLE_MS = 10000;
    const DEFAULT_429_BACKOFF_MS = 60000;

    function syncFabDesktopHide(timerData) {
        try {
            var md = typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 768px)').matches;
            var active = !!timerData;
            document.body.classList.toggle('fab-hide-desktop-timer-active', md && active);
        } catch (e) { /* ignore */ }
    }

    class FloatingTimerBar {
        constructor() {
            this.bar = null;
            this.pollTimer = null;
            this.elapsedInterval = null;
            this.timerData = null;
            this.startTime = null;
            this.startLabel = 'Start Timer';
            this.stopLabel = 'Stop';
            this.pauseLabel = 'Pause';
            this.resumeLabel = 'Resume';
            this.switchLabel = 'Switch project';
            this.projectsCache = null;
            this.switchPopover = null;
            this.backoffUntil = 0;
            this.lastFocusFetch = 0;
            this.init();
        }

        init() {
            if (!document.getElementById('floatingTimerBar')) return;
            this.bar = document.getElementById('floatingTimerBar');
            this.startLabel = this.bar.dataset.startLabel || 'Start Timer';
            this.stopLabel = this.bar.dataset.stopLabel || 'Stop';
            this.pauseLabel = this.bar.dataset.pauseLabel || 'Pause';
            this.resumeLabel = this.bar.dataset.resumeLabel || 'Resume';
            this.switchLabel = this.bar.dataset.switchLabel || 'Switch project';
            this.ensureSwitchPopover();
            this.render();
            this.fetchStatus();
            this.pollTimer = setInterval(() => this.fetchStatus(), POLL_INTERVAL_MS);
            window.addEventListener('focus', () => {
                const now = Date.now();
                if (now - this.lastFocusFetch < FOCUS_REFETCH_THROTTLE_MS) return;
                this.lastFocusFetch = now;
                this.fetchStatus();
            });
            document.addEventListener('tt:tab-resumed', () => this.fetchStatus());
            document.addEventListener('click', (evt) => {
                if (!this.switchPopover || this.switchPopover.classList.contains('hidden')) return;
                if (this.switchPopover.contains(evt.target)) return;
                if (this.bar && this.bar.contains(evt.target)) return;
                this.hideSwitchPopover();
            });
        }

        ensureSwitchPopover() {
            if (this.switchPopover) return;
            var pop = document.createElement('div');
            pop.id = 'floatingTimerSwitchPopover';
            pop.className = 'hidden fixed z-[70] w-72 max-w-[calc(100vw-1rem)] rounded-xl border border-border-light dark:border-border-dark bg-card-light dark:bg-card-dark shadow-xl p-3';
            pop.innerHTML =
                '<p class="text-sm font-semibold text-text-light dark:text-text-dark mb-2">' + escapeHtml(this.switchLabel) + '</p>' +
                '<select class="form-input w-full text-sm mb-2" data-switch-project-select aria-label="' + escapeHtml(this.switchLabel) + '"></select>' +
                '<div class="flex justify-end gap-2">' +
                    '<button type="button" class="btn btn-secondary btn-sm" data-switch-cancel>Cancel</button>' +
                    '<button type="button" class="btn btn-primary btn-sm" data-switch-apply>Apply</button>' +
                '</div>';
            document.body.appendChild(pop);
            pop.querySelector('[data-switch-cancel]').addEventListener('click', () => this.hideSwitchPopover());
            pop.querySelector('[data-switch-apply]').addEventListener('click', () => this.applySwitchProject());
            this.switchPopover = pop;
        }

        hideSwitchPopover() {
            if (this.switchPopover) this.switchPopover.classList.add('hidden');
        }

        positionSwitchPopover() {
            if (!this.switchPopover || !this.bar) return;
            var rect = this.bar.getBoundingClientRect();
            var top = Math.max(8, rect.bottom + 8);
            var left = Math.min(window.innerWidth - this.switchPopover.offsetWidth - 8, Math.max(8, rect.right - this.switchPopover.offsetWidth));
            this.switchPopover.style.top = top + 'px';
            this.switchPopover.style.left = left + 'px';
        }

        async loadProjects() {
            if (this.projectsCache) return this.projectsCache;
            try {
                const res = await fetch('/timer/projects', { credentials: 'same-origin' });
                const data = await res.json();
                this.projectsCache = Array.isArray(data.projects) ? data.projects : [];
            } catch (e) {
                this.projectsCache = [];
            }
            return this.projectsCache;
        }

        async openSwitchPopover() {
            this.ensureSwitchPopover();
            const select = this.switchPopover.querySelector('[data-switch-project-select]');
            select.innerHTML = '<option value="">Loading…</option>';
            this.switchPopover.classList.remove('hidden');
            this.positionSwitchPopover();

            const projects = await this.loadProjects();
            select.innerHTML = '';
            projects.forEach((p) => {
                const opt = document.createElement('option');
                opt.value = String(p.id);
                opt.textContent = p.name;
                if (this.timerData && this.timerData.project_id === p.id) {
                    opt.selected = true;
                }
                select.appendChild(opt);
            });
            if (!projects.length) {
                select.innerHTML = '<option value="">' + escapeHtml('No projects') + '</option>';
            }
        }

        async applySwitchProject() {
            const select = this.switchPopover.querySelector('[data-switch-project-select]');
            const projectId = select ? parseInt(select.value, 10) : NaN;
            if (!projectId) return;
            const token = this.getCsrfToken();
            try {
                const res = await fetch('/timer/switch-project', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token,
                        'Accept': 'application/json',
                    },
                    body: JSON.stringify({ project_id: projectId }),
                    credentials: 'same-origin',
                });
                const data = await res.json();
                if (!res.ok || !data.success) {
                    throw new Error(data.error || 'switch_failed');
                }
                this.hideSwitchPopover();
                await this.fetchStatus();
                this.refreshDashboardTimerWidget();
            } catch (e) {
                console.error('Switch project failed', e);
                if (window.toastManager) {
                    window.toastManager.error('Could not switch project', 'Error', 3000);
                }
            }
        }

        async fetchStatus() {
            if (document.hidden) return;
            if (Date.now() < this.backoffUntil) return;
            try {
                const res = await fetch('/timer/status', {
                    credentials: 'same-origin',
                    headers: { 'Accept': 'application/json' },
                });
                if (res.status === 429) {
                    const retryAfter = parseInt(res.headers.get('Retry-After'), 10);
                    const waitMs = (!isNaN(retryAfter) && retryAfter > 0)
                        ? retryAfter * 1000
                        : DEFAULT_429_BACKOFF_MS;
                    this.backoffUntil = Date.now() + waitMs;
                    console.warn('FloatingTimerBar: rate limited, backing off', waitMs, 'ms');
                    return;
                }
                if (!res.ok) {
                    // The fetch interceptor converts network errors (stale
                    // keep-alive connection after tab resume) into synthetic
                    // 503 responses, so retry those the same as real failures.
                    if ([502, 503, 504].includes(res.status) && !this._statusRetried) {
                        this.retryStatusFetchOnce();
                        return;
                    }
                    console.warn('FloatingTimerBar: fetch status failed', res.status);
                    return;
                }
                const data = await res.json();
                if (data.active && data.timer) {
                    this.timerData = data.timer;
                    this.startTime = (window.ttParseStart ? window.ttParseStart(data.timer.start_time) : new Date(data.timer.start_time).getTime());
                    this.render();
                    this.startElapsedUpdater();
                } else {
                    this.timerData = null;
                    this.startTime = null;
                    this.stopElapsedUpdater();
                    this.hideSwitchPopover();
                    this.render();
                }
                syncFabDesktopHide(this.timerData);
            } catch (e) {
                if (!this._statusRetried) {
                    this.retryStatusFetchOnce();
                    return;
                }
                console.warn('FloatingTimerBar: fetch status failed', e);
            }
        }

        retryStatusFetchOnce() {
            // Right after tab resume the first fetch can land on a dead
            // keep-alive connection; one delayed retry recovers transparently.
            this._statusRetried = true;
            setTimeout(() => {
                this._statusRetried = false;
                this.fetchStatus();
            }, 1500);
        }

        startElapsedUpdater() {
            this.stopElapsedUpdater();
            const update = () => {
                if (!this.timerData || !this.bar) return;
                let elapsedSec;
                if (this.timerData.paused) {
                    elapsedSec = this.timerData.current_duration || 0;
                } else {
                    elapsedSec = this.timerData.current_duration != null
                        ? this.timerData.current_duration
                        : (this.startTime ? Math.floor((Date.now() - this.startTime) / 1000) : 0);
                }
                const h = Math.floor(elapsedSec / 3600);
                const m = Math.floor((elapsedSec % 3600) / 60);
                const s = elapsedSec % 60;
                const formatted = String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
                const el = this.bar.querySelector('[data-timer-elapsed]');
                if (el) el.textContent = formatted;
                const progressEl = this.bar.querySelector('[data-timer-progress]');
                if (progressEl) progressEl.style.width = this.getProgressPercent(elapsedSec) + '%';
            };
            update();
            this.elapsedInterval = setInterval(update, 1000);
        }

        stopElapsedUpdater() {
            if (this.elapsedInterval) {
                clearInterval(this.elapsedInterval);
                this.elapsedInterval = null;
            }
        }

        startTimer() {
            const startBtn = document.querySelector('#openStartTimer');
            if (startBtn) {
                startBtn.click();
                return;
            }
            const dashboardUrl = this.bar?.dataset?.dashboardUrl || '/';
            window.location.href = dashboardUrl + (dashboardUrl.indexOf('#') >= 0 ? '' : '#start-timer');
        }

        async postTimerAction(url) {
            const token = this.getCsrfToken();
            try {
                const res = await fetch(url, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/x-www-form-urlencoded',
                        'X-CSRFToken': token,
                        'Accept': 'application/json',
                    },
                    body: 'csrf_token=' + encodeURIComponent(token),
                    credentials: 'same-origin',
                });
                const data = await res.json().catch(() => ({}));
                if (!res.ok || data.success === false) {
                    throw new Error(data.error || 'timer_action_failed');
                }
                await this.fetchStatus();
                this.refreshDashboardTimerWidget();
            } catch (e) {
                console.error('Timer action failed:', url, e);
                if (window.toastManager) {
                    window.toastManager.error('Timer action failed', 'Error', 3000);
                }
            }
        }

        stopTimer() {
            return this.postTimerAction('/timer/stop');
        }

        pauseTimer() {
            return this.postTimerAction('/timer/pause');
        }

        resumeTimer() {
            return this.postTimerAction('/timer/resume');
        }

        refreshDashboardTimerWidget() {
            document.dispatchEvent(new CustomEvent('tt:timer-status-changed'));
        }

        getCsrfToken() {
            const tokenEl = document.querySelector('meta[name="csrf-token"]');
            return tokenEl ? tokenEl.getAttribute('content') || '' : '';
        }

        getLabel() {
            if (!this.timerData) return '';
            return this.timerData.project_name || this.timerData.client_name || 'Timer';
        }

        getDailyTargetSeconds() {
            const raw = this.bar && this.bar.dataset.dailyTargetHours;
            const hours = raw ? parseFloat(raw, 10) : 8;
            const safeHours = isNaN(hours) || hours <= 0 ? 8 : hours;
            return Math.round(safeHours * 3600);
        }

        getProgressPercent(elapsedSec) {
            const target = this.getDailyTargetSeconds();
            if (!target) return 0;
            return Math.min(100, Math.round((elapsedSec / target) * 100));
        }

        render() {
            if (!this.bar) return;

            const roundBtn = 'floating-timer-bar__round flex items-center justify-center w-8 h-8 rounded-full text-text-light dark:text-text-dark hover:bg-gray-100 dark:hover:bg-gray-700 focus:outline-none focus:ring-2 focus:ring-primary/50 text-sm transition-colors shrink-0';

            if (this.timerData) {
                const isPaused = this.timerData.paused;
                const pulseClass = isPaused ? 'bg-amber-500' : 'bg-green-500 animate-pulse';
                const elapsedSec = this.timerData.current_duration != null
                    ? this.timerData.current_duration
                    : (this.startTime ? Math.floor((Date.now() - this.startTime) / 1000) : 0);
                const progressPct = this.getProgressPercent(elapsedSec);
                const label = escapeHtml(this.getLabel());
                const elapsed = this.timerData.duration_formatted || '00:00:00';
                const pauseResumeLabel = isPaused ? this.resumeLabel : this.pauseLabel;
                const pauseResumeIcon = isPaused ? 'play' : 'pause';
                const pauseResumeAction = isPaused ? 'resumeTimer' : 'pauseTimer';

                this.bar.className = 'flex shrink-0 items-center gap-1 floating-timer-bar--active';
                this.bar.innerHTML = `
                    <div class="relative flex items-center gap-1.5 px-2 py-1 rounded-full bg-gray-100 dark:bg-gray-800 border border-border-light dark:border-border-dark" title="${label}${isPaused ? ' (Paused)' : ''}">
                        <span class="absolute top-0.5 left-2 w-2 h-2 rounded-full ${pulseClass}" aria-hidden="true"></span>
                        <span class="floating-timer-bar__elapsed font-mono text-xs font-semibold tabular-nums text-text-light dark:text-text-dark pl-3 min-w-[4.5rem]" data-timer-elapsed>${elapsed}</span>
                        <button type="button" class="${roundBtn}" data-switch-project-btn title="${escapeHtml(this.switchLabel)}" aria-label="${escapeHtml(this.switchLabel)}">
                            <i class="fas fa-right-left text-xs"></i>
                        </button>
                        <button type="button" class="${roundBtn}" onclick="window.floatingTimerBar.${pauseResumeAction}()" title="${escapeHtml(pauseResumeLabel)}" aria-label="${escapeHtml(pauseResumeLabel)}">
                            <i class="fas fa-${pauseResumeIcon} text-xs"></i>
                        </button>
                        <button type="button" class="${roundBtn}" onclick="window.floatingTimerBar.stopTimer()" title="${escapeHtml(this.stopLabel)}" aria-label="${escapeHtml(this.stopLabel)}">
                            <i class="fas fa-stop text-xs"></i>
                        </button>
                        <div class="absolute -bottom-0.5 left-2 right-2 h-0.5 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden" aria-hidden="true">
                            <div class="h-full bg-primary transition-all duration-1000" data-timer-progress style="width: ${progressPct}%;"></div>
                        </div>
                    </div>
                `;
                const switchBtn = this.bar.querySelector('[data-switch-project-btn]');
                if (switchBtn) {
                    switchBtn.addEventListener('click', (evt) => {
                        evt.stopPropagation();
                        this.openSwitchPopover();
                    });
                }
                this.startElapsedUpdater();
            } else {
                this.bar.className = 'flex shrink-0 items-center justify-center';
                this.bar.innerHTML = `
                    <button type="button" class="${roundBtn} w-9 h-9" onclick="window.floatingTimerBar.startTimer()" title="${escapeHtml(this.startLabel)}" aria-label="${escapeHtml(this.startLabel)}">
                        <i class="fas fa-play text-base"></i>
                    </button>
                `;
            }
            syncFabDesktopHide(this.timerData);
        }

        destroy() {
            this.stopElapsedUpdater();
            if (this.pollTimer) clearInterval(this.pollTimer);
            if (this.switchPopover) {
                this.switchPopover.remove();
                this.switchPopover = null;
            }
        }
    }

    function escapeHtml(text) {
        // Quotes too: the result is also used inside attributes.
        return String(text ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
    }

    const style = document.createElement('style');
    style.textContent = `
        .floating-timer-bar__round { cursor: pointer; }
        .floating-timer-bar--active { max-width: 13rem; }
        @media (prefers-reduced-motion: reduce) {
            .floating-timer-bar__round .animate-pulse { animation: none; }
        }
    `;
    document.head.appendChild(style);

    window.addEventListener('DOMContentLoaded', () => {
        const container = document.getElementById('floatingTimerBar');
        if (container) {
            window.floatingTimerBar = new FloatingTimerBar();
        }
    });
})();
