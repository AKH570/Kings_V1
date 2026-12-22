(() => {
  'use strict';
  document.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  }));
  const categoryData = document.getElementById('accounts-categories');
  if (categoryData) {
    const categories = JSON.parse(categoryData.textContent);
    const type = document.getElementById('id_transaction_type');
    const select = document.getElementById('id_category');
    const particulars = document.getElementById('id_particulars');
    const options = Array.from(select.options).map(option => option.cloneNode(true));
    const update = () => {
      const selected = select.value;
      select.replaceChildren(...options.filter(option => !option.value || categories.some(category => String(category.id) === option.value && category.transaction_type === type.value)).map(option => option.cloneNode(true)));
      if (Array.from(select.options).some(option => option.value === selected)) select.value = selected;
      else select.value = '';
    };
    type.addEventListener('change', update);
    particulars.addEventListener('input', () => particulars.setCustomValidity(particulars.value.trim().length < 5 ? 'Describe the specific transaction in at least 5 characters.' : ''));
    update();
  }
  const source = document.getElementById('accounts-charts');
  if (!source || typeof Chart === 'undefined') return;
  const data = JSON.parse(source.textContent);
  const palette = ['#2676c9', '#e87835', '#198754', '#8255be', '#159a9a', '#d34a5f'];
  function chart(id, type, labels, datasets) {
    new Chart(document.getElementById('accounts-chart-' + id), {type, data: {labels, datasets}, options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {legend: {position: 'bottom'}},
      ...(type === 'doughnut' ? {} : {scales: {y: {beginAtZero: true}}})
    }});
  }
  // JavaScript values are for visualization only; all displayed balances are calculated with Decimal on the server.
  chart('cash', 'bar', data.labels, [{label: 'Cash in', data: data.income, backgroundColor: '#198754'}, {label: 'Cash out', data: data.expenses, backgroundColor: '#dc3545'}]);
  chart('expenses', 'doughnut', data.expenseLabels, [{data: data.expenseValues, backgroundColor: palette}]);
  chart('reserves', 'doughnut', data.reserveLabels, [{data: data.reserveValues, backgroundColor: palette}]);
  chart('profit', 'line', data.labels, [{label: 'Finalized distribution allocation (BDT)', data: data.profit, borderColor: '#8255be'}]);
  chart('closing', 'line', data.labels, [{label: 'Actual closing cash (BDT)', data: data.closing, borderColor: '#159a9a'}]);
})();
