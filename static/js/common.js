/* Shared front-end helpers. Everything user/data derived is inserted with
   textContent (never innerHTML) – server-rendered fragments are escaped by Jinja. */
const DAP = (() => {
  const csrf = () => document.querySelector('meta[name="csrf-token"]').content;

  async function api(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch'},
      body: JSON.stringify(body || {}),
    });
    let data;
    try { data = await response.json(); } catch (e) { data = {ok: false, error: 'Unexpected server response.'}; }
    if (!response.ok || !data.ok) throw new Error(data.error || 'The request failed.');
    return data;
  }

  async function get(url) {
    const response = await fetch(url, {headers: {'X-Requested-With': 'fetch'}});
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || 'The request failed.');
    return data;
  }

  function el(tag, attrs = {}, text = null) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== null) node.textContent = text;
    return node;
  }

  function toast(message, kind = 'error') {
    const box = document.querySelector('.flashes') || (() => {
      const holder = el('div', {class: 'flashes', role: 'status'});
      document.querySelector('main').prepend(holder);
      return holder;
    })();
    const note = el('div', {class: 'flash ' + kind}, message);
    box.appendChild(note);
    note.scrollIntoView({block: 'nearest'});
    setTimeout(() => note.remove(), 9000);
  }

  function config() {
    const node = document.getElementById('page-config');
    return node ? JSON.parse(node.textContent) : {};
  }

  function readJSON(id, fallback = null) {
    const node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : fallback;
  }

  /* Display-only theme: swaps the server's default chart colours for the UI palette. */
  const THEME = {
    '#3b5bdb': '#0f766e', '#f08c00': '#e0862b', '#2f9e44': '#6a9a3a', '#e03131': '#c53b52',
    '#7048e8': '#6356b5', '#0c8599': '#3a86c8', '#c2255c': '#a5633c', '#868e96': '#7b8a8d',
  };
  const COLOR_KEYS = new Set(['color', 'colors', 'colorway', 'fillcolor']);

  function recolor(node, isColor = false) {
    if (typeof node === 'string') return (isColor && THEME[node.toLowerCase()]) || node;
    if (Array.isArray(node)) return node.map(item => recolor(item, isColor));
    if (!node || typeof node !== 'object') return node;
    return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, recolor(v, COLOR_KEYS.has(k))]));
  }

  function plot(target, figure) {
    const node = typeof target === 'string' ? document.getElementById(target) : target;
    try { Plotly.purge(node); } catch (e) { /* nothing plotted yet */ }
    node.replaceChildren();
    return Plotly.newPlot(node, recolor(figure.data), recolor(figure.layout),
      {responsive: true, displaylogo: false, toImageButtonOptions: {format: 'png', scale: 2}});
  }

  function renderTable(container, table, onSort) {
    container.replaceChildren();
    if (!table.columns.length || !table.rows.length) {
      container.appendChild(el('div', {class: 'empty'}, 'No rows match.'));
      return;
    }
    const wrap = el('div', {class: 'table-wrap'});
    const tbl = el('table');
    const head = el('tr');
    table.columns.forEach((name, i) => {
      const th = el('th', {class: (table.numeric[i] ? 'n ' : '') + (onSort ? 'sortable' : ''), title: name}, name);
      if (onSort) th.addEventListener('click', () => onSort(name));
      head.appendChild(th);
    });
    tbl.appendChild(el('thead')).appendChild(head);
    const body = el('tbody');
    table.rows.forEach(row => {
      const tr = el('tr');
      row.forEach((cell, i) => tr.appendChild(el('td', {class: table.numeric[i] ? 'n' : '', title: cell}, cell)));
      body.appendChild(tr);
    });
    tbl.appendChild(body);
    wrap.appendChild(tbl);
    container.appendChild(wrap);
  }

  /* ------------------------------------------------------------- filters */
  class FilterBuilder {
    constructor(root) {
      this.root = root;
      this.rows = root.querySelector('.filter-rows');
      this.match = root.querySelector('[data-filter-match]');
      this.columns = readJSON('columns-json', []);
      this.operators = readJSON('operators-json', {});
      root.querySelector('[data-add-filter]').addEventListener('click', () => this.add());
    }
    add(spec = {}) {
      const row = el('div', {class: 'filter-row'});
      const col = el('select', {'aria-label': 'Column'});
      this.columns.forEach(c => col.appendChild(el('option', {value: c.name}, c.name)));
      const op = el('select', {'aria-label': 'Operator'});
      Object.entries(this.operators).forEach(([k, v]) => op.appendChild(el('option', {value: k}, v)));
      const value = el('input', {type: 'text', placeholder: 'value', 'aria-label': 'Value'});
      const remove = el('button', {type: 'button', class: 'quiet', 'aria-label': 'Remove filter'}, '×');
      const sync = () => { value.hidden = ['isnull', 'notnull'].includes(op.value); };
      op.addEventListener('change', sync);
      remove.addEventListener('click', () => row.remove());
      if (spec.column) col.value = spec.column;
      if (spec.op) op.value = spec.op;
      if (spec.value !== undefined) value.value = spec.value;
      row.append(col, op, value, remove);
      this.rows.appendChild(row);
      sync();
    }
    get() {
      return [...this.rows.children].map(r => {
        const [col, op, value] = r.querySelectorAll('select, input');
        return {column: col.value, op: op.value, value: value.value, match: this.match.value};
      }).filter(f => f.column && (['isnull', 'notnull'].includes(f.op) || f.value !== ''));
    }
    set(filters) {
      this.rows.replaceChildren();
      this.match.value = (filters && filters.length && filters[0].match) || 'all';
      (filters || []).forEach(f => this.add(f));
    }
    clear() { this.rows.replaceChildren(); this.match.value = 'all'; }
  }

  /* ------------------------------------------------------- page behaviours */
  function initPickers() {
    document.querySelectorAll('[data-picker]').forEach(picker => {
      const boxes = () => [...picker.querySelectorAll('input[type=checkbox]')];
      picker.addEventListener('click', event => {
        const mode = event.target.dataset && event.target.dataset.pick;
        if (!mode) return;
        boxes().forEach(box => {
          const group = box.closest('label').dataset.group;
          if (mode === 'all') box.checked = true;
          else if (mode === 'none') box.checked = false;
          else box.checked = (group === mode);
        });
      });
      const search = picker.querySelector('[data-search]');
      if (search) search.addEventListener('input', () => {
        const q = search.value.trim().toLowerCase();
        picker.querySelectorAll('.picker-list label').forEach(l => { l.hidden = q && !l.dataset.name.includes(q); });
      });
    });
  }

  function initTabs() {
    const buttons = document.querySelectorAll('.tabs [data-tab]');
    buttons.forEach(button => button.addEventListener('click', () => {
      buttons.forEach(b => b.classList.toggle('active', b === button));
      document.querySelectorAll('.tab-pane').forEach(p => { p.hidden = p.id !== 'tab-' + button.dataset.tab; });
      window.dispatchEvent(new Event('resize'));
    }));
  }

  function initConditionals() {
    document.querySelectorAll('form').forEach(form => {
      const items = form.querySelectorAll('[data-when], [data-when-check]');
      if (!items.length) return;
      const update = () => items.forEach(item => {
        if (item.dataset.whenCheck) {
          const box = form.elements[item.dataset.whenCheck];
          item.hidden = !(box && box.checked);
        } else {
          const [name, values] = item.dataset.when.split('=');
          const input = form.elements[name];
          item.hidden = !(input && values.split('|').includes(input.value));
        }
      });
      form.addEventListener('change', update);
      update();
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    initPickers(); initTabs(); initConditionals();
  });

  return {api, get, el, toast, plot, renderTable, FilterBuilder, config, readJSON};
})();
