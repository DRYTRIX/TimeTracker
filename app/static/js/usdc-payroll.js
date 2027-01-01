// Local review only. Never send payroll data to an external service or infer it from hours.
(function () {
    'use strict';

    function units(text) {
        if (!/^(?:0|[1-9]\d{0,17})(?:\.\d{1,6})?$/.test(text)) throw new Error('Invalid USDC amount');
        const [whole, fraction = ''] = text.split('.');
        return BigInt(whole + fraction.padEnd(6, '0'));
    }

    function decimal(value) {
        const digits = value.toString().padStart(7, '0');
        return (digits.slice(0, -6) + '.' + digits.slice(-6)).replace(/\.?0+$/, '');
    }

    function review(text, { start, end, approved }, available) {
        const funds = units(available);
        const [header, ...lines] = text.replace(/^\uFEFF/, '').replace(/\r?\n$/, '').split(/\r?\n/);
        if (header !== 'period_start,period_end,user_id,address,usdc' || !lines.length || lines.length > 50) {
            throw new Error('Invalid payment file');
        }

        const users = new Set();
        const addresses = new Set();
        let total = 0n;
        const rows = lines.map(function (line, i) {
            const fields = line.split(',');
            const [from, to, id, address, amount] = fields;
            const key = (address || '').toLowerCase();
            if (fields.length !== 5 || from !== start || to !== end ||
                !/^[1-9]\d*$/.test(id) || !Object.hasOwn(approved, id) || users.has(id) ||
                !/^0x[0-9a-fA-F]{40}$/.test(address) || /^0x0{40}$/.test(address) ||
                key === '0x833589fcd6edb6e08f4c7c32d4f71b54bda02913' || addresses.has(key)) {
                throw new Error('Invalid payroll row ' + (i + 2));
            }
            const value = units(amount);
            if (value === 0n) throw new Error('Invalid USDC amount');
            users.add(id);
            addresses.add(key);
            total += value;
            return { id, address, amount: decimal(value) };
        });
        const csv = ['address,amount', ...rows.map(row => row.address + ',' + row.amount)].join('\r\n') + '\r\n';
        return { rows, csv, total: decimal(total), gap: decimal(total > funds ? total - funds : 0n) };
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = { review };
        return;
    }

    const panel = document.getElementById('usdc-payroll');
    if (!panel) return;
    const find = name => panel.querySelector('[data-' + name + ']');
    const file = find('file');
    if (!file) return;
    const context = { start: panel.dataset.start, end: panel.dataset.end, approved: JSON.parse(panel.dataset.approved) };
    const funds = find('funds');
    const tbody = panel.querySelector('tbody');
    let revision = 0;
    let batch;

    function reset() {
        revision++;
        batch = undefined;
        find('result').hidden = true;
        find('error').hidden = true;
        find('pay').hidden = true;
        find('fund').hidden = true;
        find('total').textContent = '';
        find('gap').textContent = '';
        tbody.replaceChildren();
    }

    function clear() {
        file.value = '';
        funds.value = '';
        reset();
    }

    file.addEventListener('change', reset);
    funds.addEventListener('input', reset);
    find('clear').addEventListener('click', clear);
    window.addEventListener('pagehide', clear);

    find('review').addEventListener('click', async function () {
        reset();
        const current = revision;
        const selected = file.files[0];
        try {
            if (!selected || selected.size > 16384) throw new Error('Invalid file size');
            const text = await selected.text();
            if (current !== revision) return;
            batch = review(text, context, funds.value);
            for (const row of batch.rows) {
                const tr = tbody.insertRow();
                tr.insertCell().textContent = context.approved[row.id] + ' (#' + row.id + ')';
                tr.insertCell().textContent = row.address;
                tr.insertCell().textContent = row.amount;
            }
            find('total').textContent = batch.total;
            find('gap').textContent = batch.gap;
            find('fund').hidden = batch.gap === '0';
            find('pay').hidden = batch.gap !== '0';
            find('result').hidden = false;
        } catch {
            if (current !== revision) return;
            reset();
            find('error').hidden = false;
        }
    });

    find('save').addEventListener('click', function () {
        if (!batch) return;
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([batch.csv], { type: 'text/csv' }));
        link.download = 'base-usdc-' + context.start + '.csv';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });
})();
