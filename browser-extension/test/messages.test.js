import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { classifyError, formatElapsedHhMm } from '../lib/api.js';
import { messages } from '../lib/messages.js';

test('runtime API messages have catalog entries', () => {
  for (const file of ['lib/api.js']) {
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
