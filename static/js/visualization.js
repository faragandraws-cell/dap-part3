(() => {
  const catalog = DAP.readJSON('catalog-json');
  const cols = DAP.readJSON('chart-cols-json');
  const extra = DAP.readJSON('aggs-json');
  const saved = DAP.readJSON('saved-json', []);
  const typeSelect = document.getElementById('chart-type');
  const fieldsBox = document.getElementById('fields');
  const chartBox = document.getElementById('chart');
  const filters = new DAP.FilterBuilder(document.getElementById('viz-filters'));
  const buttons = {save: document.getElementById('save'), png: document.getElementById('dl-png'), svg: document.getElementById('dl-svg')};
  let hasChart = false;

  function option(select, value, label) { select.appendChild(DAP.el('option', {value}, label)); }

  function makeControl(field) {
    const id = 'f-' + field.name;
    if (['numeric', 'categorical', 'any'].includes(field.type)) {
      const select = DAP.el('select', {id});
      if (!field.required) option(select, '', '— none —');
      (cols[field.type] || []).forEach(c => option(select, c, c));
      return select;
    }
    if (field.type === 'int') return DAP.el('input', {id, type: 'number', value: field.default, min: 1});
    if (field.type === 'agg') {
      const select = DAP.el('select', {id}); extra.aggs.forEach(a => option(select, a, a));
      select.value = field.default || 'mean'; return select;
    }
    if (field.type === 'method') {
      const select = DAP.el('select', {id}); extra.methods.forEach(a => option(select, a, a)); return select;
    }
    if (field.type === 'orientation') {
      const select = DAP.el('select', {id}); option(select, 'v', 'Vertical'); option(select, 'h', 'Horizontal'); return select;
    }
    if (field.type === 'bool') return DAP.el('input', {id, type: 'checkbox'});
    if (field.type === 'multi_numeric') {
      const list = DAP.el('div', {id, class: 'picker picker-list', style: 'max-height:150px;grid-template-columns:1fr'});
      (cols.numeric || []).forEach(c => {
        const label = DAP.el('label');
        label.append(DAP.el('input', {type: 'checkbox', value: c}), DAP.el('span', {}, c));
        list.appendChild(label);
      });
      return list;
    }
    return DAP.el('input', {id, type: 'text'});
  }

  function buildFields(type) {
    fieldsBox.replaceChildren();
    catalog[type].fields.forEach(field => {
      const wrap = DAP.el('div', {class: 'field'});
      const control = makeControl(field);
      if (field.type === 'bool') {
        const label = DAP.el('label', {class: 'inline', for: control.id});
        label.append(control, document.createTextNode(' ' + field.label));
        wrap.appendChild(label);
      } else {
        wrap.append(DAP.el('label', {for: control.id}, field.label), control);
        control.style.width = '100%';
      }
      fieldsBox.appendChild(wrap);
    });
  }

  function readParams() {
    const params = {};
    catalog[typeSelect.value].fields.forEach(field => {
      const node = document.getElementById('f-' + field.name);
      if (field.type === 'bool') params[field.name] = node.checked;
      else if (field.type === 'int') params[field.name] = Number(node.value);
      else if (field.type === 'multi_numeric') params[field.name] = [...node.querySelectorAll('input:checked')].map(i => i.value);
      else params[field.name] = node.value;
    });
    const title = document.getElementById('title').value.trim();
    if (title) params.title = title;
    return params;
  }

  function writeParams(params) {
    catalog[typeSelect.value].fields.forEach(field => {
      const node = document.getElementById('f-' + field.name);
      const value = params[field.name];
      if (value === undefined || value === null) return;
      if (field.type === 'bool') node.checked = !!value;
      else if (field.type === 'multi_numeric') node.querySelectorAll('input').forEach(i => { i.checked = value.includes(i.value); });
      else node.value = value;
    });
    document.getElementById('title').value = params.title || '';
  }

  const payload = () => ({chart_type: typeSelect.value, params: readParams(), filters: filters.get(),
                          source: document.getElementById('source').value});

  function show(figure, notes) {
    DAP.plot(chartBox, figure);
    document.getElementById('notes').textContent = (notes || []).join(' ');
    hasChart = true;
    Object.values(buttons).forEach(b => { b.disabled = false; });
  }

  async function draw() {
    const button = document.getElementById('render');
    button.disabled = true; button.textContent = 'Drawing…';
    try { const data = await DAP.api('/visualization/api/render', payload()); show(data.figure, data.notes); }
    catch (error) { DAP.toast(error.message); }
    finally { button.disabled = false; button.textContent = 'Draw chart'; }
  }

  function addGallery(item) {
    const holder = DAP.el('div', {class: 'item', 'data-id': item.id});
    const open = DAP.el('a', {href: '#'}, item.title);
    open.addEventListener('click', async event => {
      event.preventDefault();
      try {
        const data = await DAP.get('/visualization/api/saved/' + item.id.replace(/[^a-z0-9]/gi, ''));
        typeSelect.value = data.chart_type; buildFields(data.chart_type); writeParams(data.params || {});
        filters.set(data.filters); show(data.figure, ['Saved chart.']);
      } catch (error) { DAP.toast(error.message); }
    });
    const dl = DAP.el('a', {href: '/visualization/chart/' + item.id + '.html', title: 'Download interactive HTML'}, '⭳');
    const del = DAP.el('button', {type: 'button', class: 'quiet', 'aria-label': 'Delete chart'}, '×');
    del.addEventListener('click', async () => {
      await DAP.api('/visualization/api/delete/' + item.id, {});
      holder.remove(); refreshEmpty();
    });
    holder.append(open, dl, del);
    document.getElementById('gallery').appendChild(holder);
    refreshEmpty();
  }
  function refreshEmpty() {
    document.getElementById('gallery-empty').hidden = document.getElementById('gallery').children.length > 0;
  }

  typeSelect.addEventListener('change', () => buildFields(typeSelect.value));
  document.getElementById('render').addEventListener('click', draw);
  buttons.save.addEventListener('click', async () => {
    try { addGallery(await DAP.api('/visualization/api/save', payload())); DAP.toast('Chart saved to the gallery.', 'success'); }
    catch (error) { DAP.toast(error.message); }
  });
  buttons.png.addEventListener('click', () => Plotly.downloadImage(chartBox, {format: 'png', filename: 'chart', scale: 2}));
  buttons.svg.addEventListener('click', () => Plotly.downloadImage(chartBox, {format: 'svg', filename: 'chart'}));
  document.getElementById('source').addEventListener('change', e => {
    const url = new URL(window.location); url.searchParams.set('source', e.target.value); window.location = url;
  });

  buildFields(typeSelect.value);
  saved.forEach(addGallery);
  refreshEmpty();
})();
