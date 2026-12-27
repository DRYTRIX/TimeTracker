import React, { useEffect, useState } from 'react';
import { classifyAxiosError } from '../services/api.js';
import { EmptyState, SkeletonList, ViewHeader } from '../components/ui.jsx';
import { listItems } from '../utils/format.js';
import { t } from '../i18n/i18n.js';

export function KanbanView({ projects, apiClient, showToast }) {
  const [projectId, setProjectId] = useState('');
  const [columns, setColumns] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [newTaskName, setNewTaskName] = useState('');

  useEffect(() => {
    if (!projectId && projects[0]) setProjectId(String(projects[0].id));
  }, [projects, projectId]);

  const load = async (pid = projectId) => {
    if (!pid) return;
    setLoading(true);
    try {
      const [colsRes, tasksRes] = await Promise.all([
        apiClient.getKanbanColumns({ project_id: pid }),
        apiClient.getTasks({ project_id: pid, per_page: 100 }),
      ]);
      setColumns(listItems(colsRes, 'columns', 'kanban_columns'));
      setTasks(listItems(tasksRes, 'tasks'));
    } catch (error) {
      showToast(classifyAxiosError(error).message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (projectId) load(projectId);
  }, [projectId]);

  const moveTask = async (taskId, columnKey) => {
    try {
      await apiClient.updateTask(taskId, { status: columnKey, kanban_column: columnKey });
      showToast(t('kanban.taskMoved', 'Task moved'), 'success');
      await load();
    } catch (error) {
      showToast(classifyAxiosError(error).message, 'error');
    }
  };

  const createTask = async () => {
    if (!projectId || !newTaskName.trim()) return;
    try {
      const firstCol = columns[0];
      await apiClient.createTask({
        project_id: Number(projectId),
        name: newTaskName.trim(),
        status: firstCol?.key || 'todo',
      });
      setNewTaskName('');
      showToast(t('kanban.taskCreated', 'Task created'), 'success');
      await load();
    } catch (error) {
      showToast(classifyAxiosError(error).message, 'error');
    }
  };

  const tasksForColumn = (col) => {
    const key = col.key || col.status || String(col.id);
    return tasks.filter((t) => {
      const status = t.status || t.kanban_column || t.column_key;
      return String(status) === String(key) || String(t.kanban_column_id) === String(col.id);
    });
  };

  return (
    <div className="view-stack">
      <ViewHeader
        title={t('nav.kanban', 'Kanban')}
        subtitle={t('kanban.subtitle', 'Project board using API columns and tasks.')}
        action={
          <button className="btn small" onClick={() => load()} disabled={loading}>
            {t('common.refresh', 'Refresh')}
          </button>
        }
      />
      <div className="form-grid report-filters">
        <label>
          {t('kanban.project', 'Project')}
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">{t('kanban.selectProject', 'Select project')}</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('kanban.newTask', 'New task')}
          <input
            value={newTaskName}
            onChange={(e) => setNewTaskName(e.target.value)}
            placeholder={t('kanban.taskNamePlaceholder', 'Task name')}
          />
        </label>
        <button className="btn primary" onClick={createTask} disabled={!projectId}>
          {t('kanban.addTask', 'Add task')}
        </button>
      </div>
      {loading ? (
        <SkeletonList />
      ) : (
        <div className="kanban-board">
          {columns.length ? (
            columns.map((col) => {
              const colTasks = tasksForColumn(col);
              const wip = col.wip_limit ?? col.wipLimit;
              return (
                <div className="kanban-column" key={col.id || col.key}>
                  <div className="kanban-column-head">
                    <strong>{col.label || col.name || col.key}</strong>
                    <span>
                      {colTasks.length}
                      {wip != null ? ` / ${wip}` : ''}
                    </span>
                  </div>
                  {colTasks.map((task) => (
                    <div className="kanban-card" key={task.id}>
                      <strong>{task.name || task.title}</strong>
                      <select
                        value={task.status || task.kanban_column || col.key || ''}
                        onChange={(e) => moveTask(task.id, e.target.value)}
                      >
                        {columns.map((c) => (
                          <option key={c.id || c.key} value={c.key || c.status || c.id}>
                            {t('kanban.moveTo', 'Move to {{column}}', { column: c.label || c.name || c.key })}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              );
            })
          ) : (
            <EmptyState
              title={t('kanban.noColumnsTitle', 'No columns')}
              text={t('kanban.noColumnsText', 'Create Kanban columns in the web app or enable the module.')}
            />
          )}
        </div>
      )}
    </div>
  );
}
