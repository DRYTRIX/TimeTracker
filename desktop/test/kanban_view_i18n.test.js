'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..', 'src/renderer-react/src');
const view = fs.readFileSync(path.join(root, 'views/KanbanView.jsx'), 'utf8');
const enText = fs.readFileSync(path.join(root, 'i18n/en.json'), 'utf8');
const deText = fs.readFileSync(path.join(root, 'i18n/de.json'), 'utf8');
const en = JSON.parse(enText);
const de = JSON.parse(deText);

// i18n.js imports its JSON catalogs without import attributes, so Node cannot
// import it directly. Inline the catalogs and load the real module source.
async function loadI18n() {
  const src = fs
    .readFileSync(path.join(root, 'i18n/i18n.js'), 'utf8')
    .replace("import en from './en.json';", `const en = ${enText};`)
    .replace("import de from './de.json';", `const de = ${deText};`);
  return import(`data:text/javascript,${encodeURIComponent(src)}`);
}

const EXPECTED = {
  subtitle: ['Project board using API columns and tasks.', 'Projekt-Board mit Spalten und Aufgaben aus der API.'],
  project: ['Project', 'Projekt'],
  selectProject: ['Select project', 'Projekt auswählen'],
  newTask: ['New task', 'Neue Aufgabe'],
  taskNamePlaceholder: ['Task name', 'Aufgabenname'],
  addTask: ['Add task', 'Aufgabe hinzufügen'],
  taskMoved: ['Task moved', 'Aufgabe verschoben'],
  taskCreated: ['Task created', 'Aufgabe erstellt'],
  moveTo: ['Move to {{column}}', 'Verschieben nach {{column}}'],
  noColumnsTitle: ['No columns', 'Keine Spalten'],
  noColumnsText: [
    'Create Kanban columns in the web app or enable the module.',
    'Lege Kanban-Spalten in der Web-App an oder aktiviere das Modul.',
  ],
};

test('KanbanView imports t from the i18n module', () => {
  assert.match(view, /import \{ t \} from '\.\.\/i18n\/i18n\.js';/);
});

test('every kanban key has the expected English and German catalog value', () => {
  assert.ok(en.kanban, 'en.json has no kanban namespace');
  assert.ok(de.kanban, 'de.json has no kanban namespace');
  assert.deepEqual(Object.keys(en.kanban).sort(), Object.keys(EXPECTED).sort());
  assert.deepEqual(Object.keys(de.kanban).sort(), Object.keys(EXPECTED).sort());
  for (const [key, [enValue, deValue]] of Object.entries(EXPECTED)) {
    assert.equal(en.kanban[key], enValue, `en kanban.${key}`);
    assert.equal(de.kanban[key], deValue, `de kanban.${key}`);
  }
});

test('KanbanView calls t() with the expected key and English fallback at each location', () => {
  const calls = [
    ...Object.entries(EXPECTED)
      .filter(([key]) => key !== 'moveTo')
      .map(([key, [enValue]]) => `t('kanban.${key}', '${enValue}')`),
    "t('nav.kanban', 'Kanban')",
    "t('common.refresh', 'Refresh')",
  ];
  for (const call of calls) assert.ok(view.includes(call), `missing ${call}`);
  assert.match(view, /t\('kanban\.moveTo', 'Move to \{\{column\}\}', \{ column: c\.label \|\| c\.name \|\| c\.key \}\)/);
});

test('KanbanView keeps no untranslated display strings', () => {
  assert.doesNotMatch(view, /showToast\('Task (moved|created)'/);
  assert.doesNotMatch(view, /(title|subtitle|placeholder|text)="[^"{]*"/);
  assert.doesNotMatch(view, />\s*(Refresh|Select project|Add task|Project|New task)\s*</);
  assert.doesNotMatch(view, /Move to \{c\./);
  // every kanban.* key used in the view exists in both catalogs
  for (const m of view.matchAll(/t\('kanban\.(\w+)'/g)) {
    assert.ok(en.kanban?.[m[1]], `en missing ${m[1]}`);
    assert.ok(de.kanban?.[m[1]], `de missing ${m[1]}`);
  }
});

test('t() returns German for kanban keys, interpolates, and falls back to English', async () => {
  const { t, setLocale } = await loadI18n();
  try {
    setLocale('de');
    assert.equal(t('kanban.selectProject', 'Select project'), 'Projekt auswählen');
    assert.equal(t('kanban.addTask', 'Add task'), 'Aufgabe hinzufügen');
    assert.equal(t('kanban.moveTo', 'Move to {{column}}', { column: 'Done' }), 'Verschieben nach Done');
    assert.equal(t('common.refresh', 'Refresh'), 'Aktualisieren');
    assert.equal(t('kanban.notInCatalog', 'English fallback'), 'English fallback');

    setLocale('en');
    assert.equal(t('kanban.selectProject', 'Select project'), 'Select project');
    assert.equal(t('kanban.moveTo', 'Move to {{column}}', { column: 'Done' }), 'Move to Done');
  } finally {
    setLocale('en');
  }
});
