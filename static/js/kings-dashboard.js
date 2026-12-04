/* King's dashboard: presentation only; source amounts come from Django. */
(() => {
  'use strict';
  const money = new Intl.NumberFormat('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const colors = {fmp: '#a71b68', foodpanda: '#e9a63c', total: '#5869b8'};
  const toggle = document.querySelector('[data-lte-toggle="sidebar"]');
  const sidebar = document.getElementById('dashboard-sidebar');
  const mobile = window.matchMedia('(max-width: 991.98px)');
  function syncSidebar() {
    const open = mobile.matches ? document.body.classList.contains('sidebar-open') : !document.body.classList.contains('sidebar-collapse');
    toggle.setAttribute('aria-expanded', String(open));
    sidebar.inert = !open;
  }
  new MutationObserver(syncSidebar).observe(document.body, {attributes: true, attributeFilter: ['class']});
  mobile.addEventListener('change', syncSidebar);
  syncSidebar();
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && mobile.matches && document.body.classList.contains('sidebar-open')) {
      toggle.click();
      toggle.focus();
    }
  });
  function status(id, message) {
    document.getElementById(id).hidden = true;
    document.getElementById(`${id}-status`).textContent = message;
  }
  const ids = ['daily-channel-chart', 'distribution-chart', 'daily-trend-chart', 'salesChart', 'monthlyTotalsChart'];
  if (typeof Chart === 'undefined') {
    ids.forEach(id => status(id, 'Chart unavailable. Sales figures remain available in the report.'));
    return;
  }
  Chart.defaults.font.family = 'system-ui, -apple-system, Segoe UI, sans-serif';
  Chart.defaults.color = '#666477';

  function options() {
    return {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: {mode: 'index', intersect: false},
      plugins: {
        legend: {position: 'bottom', labels: {usePointStyle: true, boxWidth: 8, padding: 18}},
        tooltip: {callbacks: {label: context => `${context.dataset.label}: ${money.format(context.parsed.y)}`}}
      },
      scales: {
        x: {grid: {display: false}, ticks: {maxRotation: 45, autoSkip: true, maxTicksLimit: 12}},
        y: {beginAtZero: true, border: {display: false}, grid: {color: '#efedf3'}, ticks: {callback: value => money.format(value)}}
      }
    };
  }
  function draw(id, type, labels, datasets, customOptions) {
    if (!labels.length) { status(id, 'No sales data available for this period.'); return; }
    const canvas = document.getElementById(id);
    canvas.hidden = false;
    document.getElementById(`${id}-status`).textContent = '';
    try { new Chart(canvas, {type, data: {labels, datasets}, options: customOptions || options()}); }
    catch (error) { status(id, 'Chart unavailable. Sales figures remain available in the report.'); console.error(`Unable to draw ${id}`, error); }
  }
  // Aggregate duplicate dates in integer cents; keep the original ledger rows intact.
  const days = new Map();
  document.querySelectorAll('#daily-sales-table tbody tr[data-sale-date]').forEach(row => {
    const {saleDate, fmp, foodpanda, total} = row.dataset;
    const values = [fmp, foodpanda, total].map(value => Math.round(Number(value) * 100));
    if (!values.every(Number.isFinite)) return;
    const day = days.get(saleDate) || [0, 0, 0];
    days.set(saleDate, day.map((value, index) => value + values[index]));
  });
  const dates = [...days.keys()].sort();
  const labels = dates.map(value => {
    const [year, month, day] = value.split('-').map(Number);
    return new Date(year, month - 1, day).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'});
  });
  const series = index => dates.map(date => days.get(date)[index] / 100);
  draw('daily-channel-chart', 'bar', labels, [
    {label: 'FMP', data: series(0), backgroundColor: colors.fmp, borderRadius: 4, maxBarThickness: 24},
    {label: 'Foodpanda', data: series(1), backgroundColor: colors.foodpanda, borderRadius: 4, maxBarThickness: 24}
  ]);
  const trendOptions = options();
  trendOptions.plugins.legend.display = false;
  draw('daily-trend-chart', 'line', labels, [{label: 'Total Sales', data: series(2), borderColor: colors.total, backgroundColor: '#5869b812', fill: true, tension: 0.2, pointRadius: dates.length > 20 ? 2 : 4, pointHoverRadius: 6}], trendOptions);
  const distribution = ['fmp-total', 'foodpanda-total'].map(id => Number(document.getElementById(id).dataset.value));
  if (!distribution.every(Number.isFinite) || distribution.some(value => value < 0)) {
    status('distribution-chart', 'Sales distribution is unavailable for negative or invalid totals. See the summary cards.');
  } else if (!distribution.some(value => value > 0)) {
    status('distribution-chart', 'No sales to display for this reporting month.');
  } else {
    draw('distribution-chart', 'doughnut', ['FMP', 'Foodpanda'], [{data: distribution, backgroundColor: [colors.fmp, colors.foodpanda], borderWidth: 4, borderColor: '#fff', hoverOffset: 5}], {
      responsive: true, maintainAspectRatio: false, cutout: '74%', animation: false,
      plugins: {legend: {display: false}, tooltip: {callbacks: {label: context => `${context.label}: ${money.format(context.parsed)} (${(context.parsed / distribution.reduce((a, b) => a + b, 0) * 100).toFixed(1)}%)`}}}
    });
  }
  // Existing monthly arrays are serialized with Django json_script, without inline code.
  try {
    const read = id => JSON.parse(document.getElementById(id).textContent);
    const monthlyLabels = read('monthly-labels');
    const averageOptions = options();
    averageOptions.plugins.legend.display = false;
    draw('salesChart', 'bar', monthlyLabels, [{label: 'Average Daily Sale', data: read('monthly-averages'), backgroundColor: colors.fmp, borderRadius: 4, maxBarThickness: 36}], averageOptions);
    draw('monthlyTotalsChart', 'bar', monthlyLabels, [
      {label: 'Grand Total Sale', data: read('monthly-grand-totals'), backgroundColor: colors.total, borderRadius: 3},
      {label: 'Foodpanda Sale', data: read('monthly-foodpanda-totals'), backgroundColor: colors.foodpanda, borderRadius: 3}
    ]);
  } catch (error) {
    ['salesChart', 'monthlyTotalsChart'].forEach(id => status(id, 'Monthly chart data is unavailable.'));
    console.error('Unable to read monthly chart data', error);
  }
})();
