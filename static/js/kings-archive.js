(() => {
  'use strict';
  const table = document.getElementById('archive-table');
  if (!table) return;
  const rows = Array.from(table.querySelectorAll('[data-archive-row]'));
  if (!rows.length) return;
  const search = document.getElementById('archive-search');
  const year = document.getElementById('archive-year');
  const size = document.getElementById('archive-size');
  const previous = document.getElementById('archive-prev');
  const next = document.getElementById('archive-next');
  const headers = Array.from(table.querySelectorAll('th'));
  let page = 1;
  let column = -1;
  let direction = 1;
  const searchable = new Map(rows.map(row => [row, Array.from(row.cells).map(cell => cell.firstChild.textContent).join(' ').toLocaleLowerCase()]));
  Array.from(new Set(rows.map(row => row.dataset.year))).sort().reverse().forEach(value => year.add(new Option(value, value)));
  function render() {
    const query = search.value.trim().toLocaleLowerCase();
    const filtered = rows.filter(row => (!year.value || row.dataset.year === year.value) && searchable.get(row).includes(query));
    if (column >= 0) filtered.sort((a, b) => {
      const av = a.cells[column].dataset.sort;
      const bv = b.cells[column].dataset.sort;
      return direction * (column === 0 ? av.localeCompare(bv) : Number(av) - Number(bv));
    });
    const limit = size.value === 'all' ? Math.max(filtered.length, 1) : Number(size.value);
    const pages = Math.max(1, Math.ceil(filtered.length / limit));
    page = Math.min(page, pages);
    rows.forEach(row => { row.hidden = true; });
    filtered.slice((page - 1) * limit, page * limit).forEach(row => {
      table.tBodies[0].appendChild(row);
      row.hidden = false;
    });
    document.getElementById('archive-no-results').hidden = filtered.length !== 0;
    const start = filtered.length ? (page - 1) * limit + 1 : 0;
    document.getElementById('archive-status').textContent = `Showing ${start}\u2013${Math.min(page * limit, filtered.length)} of ${filtered.length} months (${rows.length} total)`;
    document.getElementById('archive-page').textContent = `Page ${page} of ${pages}`;
    previous.disabled = page <= 1;
    next.disabled = page >= pages;
    headers.forEach((header, index) => header.setAttribute('aria-sort', index === column ? (direction === 1 ? 'ascending' : 'descending') : 'none'));
  }
  function resetPage() { page = 1; render(); }
  search.addEventListener('input', resetPage);
  year.addEventListener('change', resetPage);
  size.addEventListener('change', resetPage);
  previous.addEventListener('click', () => { page -= 1; render(); });
  next.addEventListener('click', () => { page += 1; render(); });
  document.getElementById('archive-reset').addEventListener('click', () => {
    search.value = ''; year.value = ''; size.value = '10'; column = -1; direction = 1; resetPage();
  });
  table.querySelectorAll('.archive-sort').forEach(button => {
    button.disabled = false;
    button.addEventListener('click', () => {
      const selected = Number(button.dataset.column);
      direction = selected === column ? -direction : 1;
      column = selected;
      resetPage();
    });
  });
  document.querySelectorAll('.archive-controls').forEach(control => { control.hidden = false; });
  render();
})();
