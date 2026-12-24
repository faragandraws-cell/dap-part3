(() => {
  const ARRAY_FIELDS = new Set(['group_cols', 'value_cols', 'funcs', 'columns']);
  const source = DAP.config().source;

  function collect(form) {
    const body = {source};
    for (const input of form.querySelectorAll('input, select')) {
      if (!input.name) continue;
      if (input.type === 'checkbox') {
        if (ARRAY_FIELDS.has(input.name)) { (body[input.name] = body[input.name] || []); if (input.checked) body[input.name].push(input.value); }
        else body[input.name] = input.checked;
      } else body[input.name] = input.value;
    }
    return body;
  }

  document.querySelectorAll('form[data-api]').forEach(form => {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const out = document.getElementById(form.dataset.target);
      const plotId = form.dataset.plot;
      const button = form.querySelector('button[type=submit]');
      button.disabled = true;
      try {
        const data = await DAP.api('/eda/api/' + form.dataset.api, collect(form));
        out.innerHTML = data.html;                      // server-rendered, escaped by Jinja
        const holder = plotId ? document.getElementById(plotId) : null;
        if (holder) { holder.replaceChildren(); if (data.figure) DAP.plot(holder, data.figure); }
        else if (data.figure) {                          // frequency tab: chart below the table
          const chart = DAP.el('div'); out.appendChild(chart); DAP.plot(chart, data.figure);
        }
      } catch (error) { out.replaceChildren(); DAP.toast(error.message); }
      finally { button.disabled = false; }
    });
  });
})();
