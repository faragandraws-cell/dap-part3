(() => {
  const state = {page: 1, sort: null, desc: false};
  const builder = new DAP.FilterBuilder(document.getElementById('explorer-filters'));
  const source = DAP.config().source;
  const holder = document.getElementById('rows-table');

  async function load() {
    try {
      const data = await DAP.api('/explorer/rows', {
        page: state.page, sort: state.sort, desc: state.desc, filters: builder.get(), source,
      });
      state.page = data.page;
      DAP.renderTable(holder, data.table, column => {
        state.desc = state.sort === column ? !state.desc : false;
        state.sort = column;
        load();
      });
      document.getElementById('row-count').textContent =
        `${data.filtered.toLocaleString()} of ${data.total.toLocaleString()} rows`;
      document.getElementById('page-info').textContent = `Page ${data.page} of ${data.pages}`;
      document.getElementById('prev').disabled = data.page <= 1;
      document.getElementById('next').disabled = data.page >= data.pages;
    } catch (error) { DAP.toast(error.message); }
  }

  document.getElementById('apply-filters').addEventListener('click', () => { state.page = 1; load(); });
  document.getElementById('clear-filters').addEventListener('click', () => { builder.clear(); state.page = 1; load(); });
  document.getElementById('prev').addEventListener('click', () => { state.page--; load(); });
  document.getElementById('next').addEventListener('click', () => { state.page++; load(); });
  load();
})();
