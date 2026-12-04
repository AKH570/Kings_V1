(() => {
    const page = document.querySelector('.live-sales');
    if (!page) return;
    const form = document.getElementById('live-sales-filters');
    const date = document.getElementById('report-date');
    const button = document.getElementById('refresh-sales');
    const status = document.getElementById('sales-status');
    const updated = document.getElementById('sales-updated');
    const rows = document.getElementById('sales-rows');
    let busy = false;
    let shownDate = null;

    async function refresh() {
        if (busy || !form.reportValidity()) return;
        busy = true;
        button.disabled = true;
        date.disabled = true;
        const selected = date.value;
        if (shownDate !== selected) {
            rows.replaceChildren();
            updated.textContent = 'No report loaded for this date yet.';
            shownDate = null;
        }
        status.dataset.error = 'false';
        status.textContent = 'Refreshing sales report…';
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 55000);
        try {
            const response = await fetch(`${page.dataset.endpoint}?date=${encodeURIComponent(selected)}`, {
                credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
            });
            if (response.redirected) throw new Error('Your session expired. Please sign in again.');
            if (!response.headers.get('content-type')?.includes('application/json')) {
                throw new Error('The report could not be loaded. Please try again.');
            }
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'The portal is unavailable.');
            const fragment = document.createDocumentFragment();
            data.rows.forEach(row => {
                const tr = document.createElement('tr');
                if (row.branch.toUpperCase() === 'TOTAL') tr.className = 'total-row';
                ['branch', 'actual_sales', 'customer_order', 'cash_amount'].forEach(key => {
                    const td = document.createElement('td');
                    td.textContent = key === 'branch' ? row[key] : Number(row[key]).toLocaleString('en-BD', {
                        minimumFractionDigits: 2, maximumFractionDigits: 2,
                    });
                    tr.appendChild(td);
                });
                fragment.appendChild(tr);
            });
            rows.replaceChildren(fragment);
            shownDate = data.date;
            updated.textContent = `Report: ${data.date} · Last fetched: ${new Date(data.fetched_at).toLocaleString('en-GB', { timeZone: 'Asia/Dhaka' })} (Dhaka)`;
            status.textContent = 'Connected · Refreshes every 60 seconds.';
        } catch (error) {
            status.dataset.error = 'true';
            status.textContent = (error.name === 'AbortError' ? 'The portal took too long to respond.' : error.message)
                + (shownDate ? ' Showing the last fetched figures; they may be out of date.' : ' No sales figures are available.');
        } finally {
            clearTimeout(timeout);
            busy = false;
            button.disabled = false;
            date.disabled = false;
        }
    }
    form.addEventListener('submit', event => { event.preventDefault(); refresh(); });
    date.addEventListener('change', refresh);
    setInterval(() => { if (!document.hidden) refresh(); }, 60000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
    refresh();
})();
