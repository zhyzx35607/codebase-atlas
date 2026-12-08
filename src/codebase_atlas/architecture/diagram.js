(() => {
  const graph = JSON.parse(document.getElementById('diagram-data').textContent);
  const byId = (id) => document.getElementById(id);
  graph.nodes = graph.nodes.map((node) => ({
    ...node,
    directory: node.directory || node.path.replace(/\\/g, '/').split('/').slice(0, -1).join('/') || '.',
    language: node.language || (node.path.endsWith('.rs') ? 'rust' : 'python'),
  }));
  const nodes = new Map(graph.nodes.map((node) => [node.id, node]));
  const svg = byId('diagram').querySelector('svg');
  const packageFilter = byId('package-filter');
  const directoryFilter = byId('directory-filter');
  const languageFilter = byId('language-filter');
  const filters = [packageFilter, directoryFilter, languageFilter];
  const svgNodes = new Map(
    [...svg.querySelectorAll('[data-node]')].map((element) => [element.dataset.node, element]),
  );
  let selected = null;
  const matches = (item) =>
    (!packageFilter.value || item.package === packageFilter.value || item.package.startsWith(packageFilter.value + '.')) &&
    (!directoryFilter.value || item.directory === directoryFilter.value || item.directory.startsWith(directoryFilter.value + '/')) &&
    (!languageFilter.value || item.language === languageFilter.value);
  const visibleNodes = () => graph.nodes.filter(matches);
  const visibleEdges = () => {
    const ids = new Set(visibleNodes().map((node) => node.id));
    return graph.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target));
  };

  const directories = new Set();
  graph.nodes.forEach((node) => {
    const parts = node.directory.split('/');
    parts.forEach((_, index) => directories.add(parts.slice(0, index + 1).join('/')));
  });
  for (const [filter, values] of [
    [packageFilter, graph.clusters.map((cluster) => cluster.id)],
    [directoryFilter, [...directories].sort()],
    [languageFilter, [...new Set(graph.nodes.map((node) => node.language))].sort()],
  ]) {
    for (const value of values) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = value;
      filter.append(option);
    }
  }

  function sourceHref(node, symbol) {
    const item = symbol || node;
    const root = String(graph.source_root || '.').replace(/\\/g, '/').replace(/\/+$/, '');
    const path = (root + '/' + (item.path || node.path).replace(/\\/g, '/'))
      .split('/').map(encodeURIComponent).join('/');
    return path + '#L' + (item.lineno || 1);
  }

  function showSource(node, symbol) {
    const item = symbol || node;
    byId('source-title').textContent = symbol ? symbol.qualname || symbol.name : node.name;
    byId('source-location').textContent = (item.path || node.path) + ':' + (item.lineno || 1) + ' · ' + node.id;
    const link = byId('source-link');
    link.href = sourceHref(node, symbol);
    link.hidden = false;
    const code = byId('source-code');
    code.replaceChildren();
    const source = item.source || '# 此模块没有已保存的源码片段。';
    String(source).replace(/\r\n/g, '\n').split('\n').forEach((line, number) => {
      const row = document.createElement('span');
      row.className = 'source-line';
      row.dataset.line = String((item.lineno || 1) + number);
      const gutter = document.createElement('span');
      gutter.className = 'line-number';
      gutter.textContent = row.dataset.line;
      row.append(gutter, document.createTextNode(line || ' '));
      code.append(row);
    });
    document.querySelectorAll('#symbol-list button').forEach((button) => button.classList.toggle('active', button.dataset.symbol === symbol?.id));
    code.scrollTop = 0;
  }

  function highlight() {
    const incoming = new Set(graph.edges.filter((edge) => edge.target === selected).map((edge) => edge.source));
    const outgoing = new Set(graph.edges.filter((edge) => edge.source === selected).map((edge) => edge.target));
    svg.querySelectorAll('[data-node]').forEach((element) => {
      const id = element.dataset.node;
      element.classList.toggle('selected', id === selected);
      element.classList.toggle('incoming', id !== selected && incoming.has(id));
      element.classList.toggle('outgoing', id !== selected && outgoing.has(id));
      element.classList.toggle('muted', Boolean(selected && id !== selected && !incoming.has(id) && !outgoing.has(id)));
      element.setAttribute('aria-pressed', String(id === selected));
    });
    svg.querySelectorAll('.diagram-edge').forEach((edge) => {
      edge.classList.toggle('incoming', edge.dataset.target === selected);
      edge.classList.toggle('outgoing', edge.dataset.source === selected);
      edge.classList.toggle('muted', Boolean(selected && edge.dataset.source !== selected && edge.dataset.target !== selected));
    });
  }

  function selectNode(id) {
    const node = nodes.get(id);
    selected = id;
    const list = byId('symbol-list');
    list.replaceChildren();
    for (const symbol of node.symbols || []) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.symbol = symbol.id;
      button.textContent = symbol.qualname || symbol.name;
      button.addEventListener('click', () => showSource(node, symbol));
      list.append(button);
    }
    const dependencies = byId('dependencies');
    dependencies.replaceChildren();
    for (const [label, items] of [
      ['被依赖', graph.edges.filter((edge) => edge.target === id).map((edge) => edge.source)],
      ['依赖于', graph.edges.filter((edge) => edge.source === id).map((edge) => edge.target)],
    ]) {
      const row = document.createElement('p');
      row.append(label + ': ');
      if (!items.length) row.append('无');
      items.forEach((item, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = item;
        button.addEventListener('click', () => {
          if (!matches(nodes.get(item))) {
            filters.forEach((filter) => { filter.value = ''; });
            applyFilter();
          }
          selectNode(item);
        });
        if (index) row.append(', ');
        row.append(button);
      });
      dependencies.append(row);
    }
    showSource(node, node.symbols?.[0]);
    highlight();
    history.replaceState(null, '', '#module=' + encodeURIComponent(id));
  }

  function applyFilter() {
    const nodes = visibleNodes();
    const ids = new Set(nodes.map((node) => node.id));
    const edges = visibleEdges();
    const relationshipCounts = new Map(nodes.map((node) => [node.id, 0]));
    edges.forEach((edge) => {
      relationshipCounts.set(edge.source, relationshipCounts.get(edge.source) + 1);
      relationshipCounts.set(edge.target, relationshipCounts.get(edge.target) + 1);
    });
    nodes.forEach((node) => {
      const stats = svgNodes.get(node.id).querySelector('.node-stats');
      stats.textContent = `${stats.dataset.symbolCount} 个符号 · ${relationshipCounts.get(node.id)} 条关系`;
    });
    svg.querySelectorAll('[data-node]').forEach((node) => node.classList.toggle('is-hidden', !ids.has(node.dataset.node)));
    svg.querySelectorAll('.diagram-edge').forEach((edge) => edge.classList.toggle('is-hidden', !ids.has(edge.dataset.source) || !ids.has(edge.dataset.target)));
    const boxes = [];
    svg.querySelectorAll('.diagram-cluster').forEach((box) => {
      const cluster = graph.clusters.find((item) => item.id === box.dataset.package);
      const visible = cluster.nodes.some((id) => ids.has(id));
      box.classList.toggle('is-hidden', !visible);
      if (visible) boxes.push(box);
    });
    if (boxes.length) {
      const top = Math.min(...boxes.map((box) => Number(box.dataset.top))) - 20;
      const bottom = Math.max(...boxes.map((box) => Number(box.dataset.top) + Number(box.dataset.height))) + 20;
      svg.setAttribute('viewBox', '0 ' + top + ' 940 ' + (bottom - top));
      svg.setAttribute('height', String(bottom - top));
    }
    byId('diagram-summary').textContent = ids.size + ' 个模块 · ' + edges.length + ' 条关系';
    if (selected && !ids.has(selected)) {
      selected = null;
      byId('source-title').textContent = '选择一个模块';
      byId('source-location').textContent = '选择可见节点以查看源码。';
      byId('source-link').hidden = true;
      byId('source-link').removeAttribute('href');
      byId('source-code').replaceChildren();
      byId('symbol-list').replaceChildren();
      byId('dependencies').replaceChildren();
      history.replaceState(null, '', location.pathname + location.search);
    }
    highlight();
  }

  svg.querySelectorAll('[data-node]').forEach((node) => {
    node.setAttribute('tabindex', '0');
    node.setAttribute('role', 'button');
    node.addEventListener('click', (event) => { event.preventDefault(); selectNode(node.dataset.node); });
    node.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectNode(node.dataset.node); }
    });
  });
  filters.forEach((filter) => filter.addEventListener('change', applyFilter));

  function download(contents, type, filename) {
    const url = URL.createObjectURL(new Blob([contents], { type }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  byId('export-mermaid').addEventListener('click', () => {
    const visible = visibleNodes();
    const ids = new Map(visible.map((node, index) => [node.id, 'n' + index]));
    const label = (value) => String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/\n/g, ' ');
    const lines = ['flowchart LR'];
    graph.clusters.forEach((cluster, index) => {
      const members = visible.filter((node) => node.package === cluster.id);
      if (!members.length) return;
      lines.push('  subgraph c' + index + '["' + label(cluster.name) + '"]');
      members.forEach((node) => lines.push('    ' + ids.get(node.id) + '["' + label(node.name) + '"]'));
      lines.push('  end');
    });
    visibleEdges().forEach((edge) => lines.push('  ' + ids.get(edge.source) + ' --> ' + ids.get(edge.target)));
    visible.forEach((node) => {
      const symbol = node.symbols?.[0] || node;
      lines.push('  click ' + ids.get(node.id) + ' "' + sourceHref(node, symbol) + '" "打开源码"');
    });
    download(lines.join('\n') + '\n', 'text/plain', 'architecture.mmd');
  });

  byId('export-svg').addEventListener('click', () => {
    const copy = svg.cloneNode(true);
    copy.querySelectorAll('.is-hidden').forEach((item) => item.remove());
    copy.querySelectorAll('[data-node]').forEach((element) => {
      const node = nodes.get(element.dataset.node);
      const symbol = node.symbols?.[0] || node;
      const link = document.createElementNS('http://www.w3.org/2000/svg', 'a');
      link.setAttribute('href', sourceHref(node, symbol));
      element.replaceWith(link);
      element.removeAttribute('role');
      element.removeAttribute('aria-pressed');
      link.append(element);
    });
    download(new XMLSerializer().serializeToString(copy), 'image/svg+xml', 'architecture.svg');
  });

  applyFilter();
  const initial = new URLSearchParams(location.hash.slice(1)).get('module');
  if (nodes.has(initial)) selectNode(initial);
})();
