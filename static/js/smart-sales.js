(() => {
  const panel = document.getElementById('smart-sales');
  const message = document.getElementById('sales-message');
  const result = document.getElementById('sales-result');
  const button = document.getElementById('extract-sales');
  const clear = document.getElementById('clear-sales');
  clear.onclick = () => { message.value = ''; result.textContent = ''; };
  button.onclick = async () => {
    const date = document.getElementById('id_create_date');
    const snapshot = [message.value, date.value, ...['FMP_sale', 'foodpanda'].map(k => document.getElementById('id_' + k).value)];
    button.disabled = clear.disabled = true;
    result.textContent = 'Extracting?';
    try {
      const response = await fetch(panel.dataset.url, {
        method: 'POST', credentials: 'same-origin',
        headers: {'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value},
        body: new URLSearchParams({message: snapshot[0], reference_date: snapshot[1]})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Extraction failed. Please try again.');
      const current = [message.value, date.value, ...['FMP_sale', 'foodpanda'].map(k => document.getElementById('id_' + k).value)];
      if (JSON.stringify(current) !== JSON.stringify(snapshot)) throw new Error('Values changed during extraction. Please extract again.');
      Object.entries(data.fields).forEach(([key, value]) => { document.getElementById('id_' + key).value = value; });
      date.value = data.date;
      result.textContent = 'Sales data extracted successfully. Please review before saving.\nSuggested date: ' + data.date + '\n' + Object.entries(data.extracted).map(([k,v]) => k + ': ' + v).join('\n') + '\n' + data.warnings.join('\n');
    } catch (error) { result.textContent = error.message || 'Extraction failed. Please try again.'; }
    finally { button.disabled = clear.disabled = false; }
  };
})();
