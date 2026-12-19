import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { classifyError, formatElapsedHhMm } from '../lib/api.js';
import { messages } from '../lib/messages.js';

test('popup message keys resolve to the original English labels and hints', () => {
  const html = readFileSync(new URL('../popup.html', import.meta.url), 'utf8');
  const keys = Array.from(html.matchAll(/data-message="([^"]+)"/g), (match) => match[1]);
  assert.deepEqual(keys.map((key) => messages[key]), [
    'TimeTracker', 'TimeTracker', 'Settings',
    'Connect to your TimeTracker server to start and stop timers from the toolbar.',
    'Open settings', 'Paused', 'Pause', 'Resume', 'Stop',
    'Client (optional filter)', 'Filters projects. Type to create a new client.',
    'Project', 'Required to start a timer. Type to create.',
    'Task (optional)', '— No task —', 'Notes (optional)', 'Start timer',
  ]);
});

test('runtime popup, picker and API messages have catalog entries', () => {
  for (const file of ['popup.js', 'lib/picker.js', 'lib/api.js']) {
    const source = readFileSync(new URL('../' + file, import.meta.url), 'utf8');
    for (const [, key] of source.matchAll(/[\s(]messages\.(\w+)/g)) {
      assert.ok(Object.hasOwn(messages, key), key);
    }
  }
});

test('popup formats timer, picker and suggestion messages with their values', () => {
  assert.equal(formatElapsedHhMm(3720), '01h:02m');
  assert.equal(messages.projectById(7), 'Project #7');
  assert.equal(messages.clientById(2), 'Client #2');
  assert.equal(messages.create('task', 'A & B'), 'Create task “A & B”');
  assert.equal(messages.suggestedProject('A & B'), 'Suggested project from tab: A & B');
});

test('API errors use English fallbacks and preserve server messages', () => {
  assert.equal(classifyError(null, { status: 404 }).message, 'Server returned HTTP 404');
  assert.equal(classifyError(null, { status: 400 }, { error: 'Invalid task' }).message, 'Invalid task');
});
