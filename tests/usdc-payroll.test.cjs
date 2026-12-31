// node --test tests/usdc-payroll.test.cjs
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { review } = require('../app/static/js/usdc-payroll.js');

const start = '2026-03-02';
const end = '2026-03-08';
const context = { start, end, approved: { 10: 'First', 11: 'Second' } };
const head = 'period_start,period_end,user_id,address,usdc\r\n';
const a = '0x' + 'a'.repeat(40);
const b = '0x' + 'b'.repeat(40);
const first = [start, end, '10', a, '12.000001'].join(',');
const second = [start, end, '11', b, '12.999999'].join(',');
const file = head + first + '\r\n' + second + '\r\n';

test('export excludes payroll metadata and preserves exact amounts', () => {
    const result = review(file, context, '18');
    assert.equal(result.total, '25');
    assert.equal(result.gap, '7');
    assert.equal(result.csv, 'address,amount\r\n' + a + ',12.000001\r\n' + b + ',12.999999\r\n');
    assert.equal(review(file, context, '25').gap, '0');
    assert.equal(review(file, context, '24.999999').gap, '0.000001');
    assert.equal(review(head + first.replace('12.000001', '9007199254740993.000001'), context, '0').gap,
        '9007199254740993.000001');
});

test('reject the entire batch for mismatched approvals, duplicates, malformed input or wrong dates', () => {
    for (const invalid of [
        head, file.replace('user_id', 'username'), file.replace(start, end), file.replace(end, start),
        file.replace(',11,', ',12,'), file.replace(',11,', ',10,'), file.replace(b, '0x' + 'A'.repeat(40)),
        file.replace(b, '0x' + '0'.repeat(40)), file.replace(a, '=1+2'), file.replace(a, a + 'a'),
        file.replace(a, '0x833589fcd6edb6e08f4c7c32d4f71b54bda02913'), file + ',more',
    ]) assert.throws(() => review(invalid, context, '22'));
});

test('reject zero payouts and ambiguous or over-precise amounts', () => {
    assert.throws(() => review(file.replace('12.999999', '0'), context, '22'));
    for (const text of ['-2', '1e5', '12.0000005', '12.', '', ' 1', '1,000', '=1']) {
        assert.throws(() => review(file.replace('12.999999', text), context, '22'));
        assert.throws(() => review(file, context, text));
    }
});

test('accept 50 distinct recipients but reject 51', () => {
    const approved = {};
    const rows = Array.from({ length: 51 }, (_, i) => {
        const id = i + 100;
        approved[id] = 'Test';
        return [start, end, id, '0x' + id.toString(16).padStart(40, '0'), '1'].join(',');
    });
    const ctx = { start, end, approved };
    assert.equal(review(head + rows.slice(0, 50).join('\n'), ctx, '0').total, '50');
    assert.throws(() => review(head + rows.join('\n'), ctx, '0'));
});
