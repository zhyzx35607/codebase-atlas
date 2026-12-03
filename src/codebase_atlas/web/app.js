(() => {
  const byId = (id) => document.getElementById(id);
  const state = { index: null, filter: 'all', query: '', symbol: null, module: null, view: 'impact' };
  const SVG_NS = 'http://www.w3.org/2000/svg';

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const moduleById = (id) => state.index.modules.find((item) => item.id === id);
  const symbolsForModule = (moduleId) => state.index.symbols.filter((item) => item.module === moduleId);
  const symbolLocation = (symbol) => `${symbol.path}:${symbol.lineno}`;

  function moduleForPath(path) {
    const candidate = String(path || '').replace(/\\/g, '/').replace(/^\.\//, '');
    return state.index.modules.find((module) => {
      const indexedPath = String(module.path || '').replace(/\\/g, '/').replace(/^\.\//, '');
      return candidate === indexedPath || candidate.endsWith(`/${indexedPath}`) || indexedPath.endsWith(`/${candidate}`);
    }) || null;
  }

  function setView(view) {
    state.view = view;
    document.querySelectorAll('.view-tab').forEach((tab) => {
      const active = tab.dataset.view === view;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', String(active));
    });
    byId('impact-view').hidden = view !== 'impact';
    byId('map-view').hidden = view !== 'map';
    byId('view-hint').textContent = view === 'impact'
      ? 'Select a symbol to trace where it is used'
      : 'Click a module to browse its symbols';
  }

  function resultRecords() {
    const symbols = state.index.symbols.map((symbol) => ({ type: 'symbol', value: symbol }));
    const modules = state.index.modules.map((module) => ({ type: 'module', value: module }));
    return [...symbols, ...modules];
  }

  function matches(record, query) {
    const item = record.value;
    const text = record.type === 'symbol'
      ? `${item.name} ${item.qualname} ${item.kind} ${item.module} ${item.path}`
      : `${item.name} ${item.id} ${item.path}`;
    return text.toLowerCase().includes(query);
  }

  function renderResults() {
    const root = byId('search-results');
    const query = state.query.trim().toLowerCase();
    const all = resultRecords().filter((record) => {
      if (state.filter === 'module' && record.type !== 'module') return false;
      if (state.filter === 'class' && (record.type !== 'symbol' || record.value.kind !== 'class')) return false;
      if (state.filter === 'function' && (record.type !== 'symbol' || !['function', 'method'].includes(record.value.kind))) return false;
      return !query || matches(record, query);
    });
    all.sort((left, right) => {
      const leftName = left.type === 'symbol' ? left.value.name : left.value.name;
      const rightName = right.type === 'symbol' ? right.value.name : right.value.name;
      const leftRank = leftName.toLowerCase().startsWith(query) ? 0 : 1;
      const rightRank = rightName.toLowerCase().startsWith(query) ? 0 : 1;
      return leftRank - rightRank || leftName.localeCompare(rightName) || String(left.value.path).localeCompare(String(right.value.path));
    });
    const shown = all.slice(0, 300);
    byId('result-count').textContent = `${all.length}${all.length > 300 ? '+' : ''} result${all.length === 1 ? '' : 's'}`;
    root.replaceChildren();

    if (!shown.length) {
      root.append(el('div', 'no-results', query ? 'No symbols or modules match this search.' : 'No Python symbols were found in this index.'));
      return;
    }

    for (const record of shown) {
      const item = record.value;
      const button = el('button', 'result-item');
      button.type = 'button';
      const active = record.type === 'symbol'
        ? state.symbol?.id === item.id
        : state.view === 'map' && state.module === item.id;
      button.classList.toggle('active', active);
      const top = el('span', 'result-top');
      const kind = record.type === 'module' ? 'module' : item.kind;
      top.append(el('span', `kind-dot ${kind}`, record.type === 'module' ? 'M' : kind === 'class' ? 'C' : 'ƒ'));
      top.append(el('span', 'result-name', record.type === 'module' ? item.name : item.name));
      button.append(top);
      button.append(el('span', 'result-path', record.type === 'module' ? item.path : `${item.path}:${item.lineno}`));
      button.addEventListener('click', () => {
        if (record.type === 'module') {
          state.module = item.id;
          setView('map');
          renderMap();
          renderResults();
        } else {
          selectSymbol(item);
        }
      });
      root.append(button);
    }
  }

  function selectSymbol(symbol) {
    state.symbol = symbol;
    state.module = symbol.module;
    byId('empty-selection').hidden = true;
    byId('symbol-detail').hidden = false;
    byId('breadcrumb-name').textContent = symbol.name;
    byId('symbol-kind').textContent = String(symbol.kind || 'symbol').toUpperCase();
    byId('symbol-kind').classList.toggle('class', symbol.kind === 'class');
    byId('symbol-name').textContent = symbol.name;
    byId('symbol-qualname').textContent = symbol.qualname || symbol.name;
    byId('symbol-location').textContent = symbolLocation(symbol);
    byId('source-lines').textContent = `L${symbol.lineno}–${symbol.end_lineno || symbol.lineno}`;
    renderSource(symbol);
    renderImpact(symbol);
    setView('impact');
    renderResults();
  }

  function renderSource(symbol) {
    const root = byId('source-code');
    root.replaceChildren();
    if (!symbol.source) {
      root.append(el('div', 'source-empty', 'No source snippet was stored for this symbol.'));
      return;
    }
    const lines = String(symbol.source).replace(/\r\n/g, '\n').split('\n');
    const start = Number(symbol.lineno) || 1;
    lines.forEach((line, index) => {
      const row = el('div', 'code-line');
      row.dataset.line = String(start + index);
      if (index === 0) row.classList.add('highlight');
      row.append(el('span', 'line-number', String(start + index)));
      row.append(el('span', 'code-text', line || ' '));
      root.append(row);
    });
  }

  function makeImpactItem(title, meta, onClick, uncertain = false) {
    const button = el('button', `impact-item${uncertain ? ' uncertain' : ''}`);
    button.type = 'button';
    const icon = document.createElementNS(SVG_NS, 'svg');
    icon.setAttribute('viewBox', '0 0 16 16');
    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', 'M3 3h10v10H3z M6 6h4 M6 8h4 M6 10h2');
    icon.append(path);
    button.append(icon);
    const copy = el('span', 'impact-item-copy');
    copy.append(el('span', 'impact-item-title', title));
    copy.append(el('span', 'impact-item-meta', meta));
    button.append(copy);
    button.addEventListener('click', onClick);
    return button;
  }

  function moduleForImport(importEdge) {
    if (importEdge.target) {
      const exactId = moduleById(importEdge.target);
      if (exactId) return exactId;
    }
    const target = String(importEdge.module || importEdge.target || '').replace(/\./g, '/').replace(/\.py$/, '');
    return state.index.modules.find((module) => {
      const path = String(module.path || '').replace(/\.py$/, '');
      return module.id === importEdge.module || module.name === importEdge.module || path === target || module.id === importEdge.target;
    }) || null;
  }

  function renderImpact(symbol) {
    const selectedModule = moduleById(symbol.module);
    const importerModules = state.index.modules.filter((module) => module.imports.some((edge) => {
      const destination = moduleForImport(edge);
      return edge.resolved && destination?.id === selectedModule?.id;
    }));
    byId('importer-count').textContent = importerModules.length;
    const importerRoot = byId('importers');
    importerRoot.replaceChildren();
    if (!importerModules.length) importerRoot.append(el('div', 'impact-empty', 'No resolved modules import this file.'));
    importerModules.forEach((module) => {
      const edge = module.imports.find((candidate) => candidate.resolved && moduleForImport(candidate)?.id === selectedModule?.id);
      importerRoot.append(makeImpactItem(module.name, `${module.path}:${edge?.line || 1}`, () => {
        const first = symbolsForModule(module.id)[0];
        if (first) selectSymbol(first);
        else {
          state.module = module.id;
          setView('map');
          renderMap();
          renderResults();
        }
      }));
    });

    const callers = new Map();
    for (const reference of state.index.references) {
      if (!reference.resolved || reference.confidence === 'heuristic' || reference.to !== symbol.id) continue;
      if (!reference.from) {
        const module = moduleForPath(reference.path);
        if (!module) continue;
        const key = `module:${module.id}:${reference.path}:${reference.line}`;
        if (!callers.has(key)) callers.set(key, { module, path: reference.path, line: reference.line });
        continue;
      }
      const caller = state.index.symbols.find((item) => item.id === reference.from);
      if (!caller) continue;
      if (!callers.has(`symbol:${caller.id}`)) callers.set(`symbol:${caller.id}`, { symbol: caller, lines: [] });
      callers.get(`symbol:${caller.id}`).lines.push(reference.line);
    }
    const callerItems = [...callers.values()].sort((a, b) => {
      const leftPath = a.symbol?.path || a.path;
      const rightPath = b.symbol?.path || b.path;
      return leftPath.localeCompare(rightPath) || (a.symbol?.lineno || a.line) - (b.symbol?.lineno || b.line);
    });
    byId('caller-count').textContent = callerItems.length;
    const callerRoot = byId('callers');
    callerRoot.replaceChildren();
    if (!callerItems.length) callerRoot.append(el('div', 'impact-empty', 'No resolved callers were found for this symbol.'));
    callerItems.forEach((callerItem) => {
      if (callerItem.symbol) {
        const { symbol: caller, lines } = callerItem;
        const uniqueLines = [...new Set(lines)].sort((a, b) => a - b);
        const lineText = uniqueLines.length > 1 ? `L${uniqueLines.join(', ')}` : `L${uniqueLines[0]}`;
        callerRoot.append(makeImpactItem(caller.qualname || caller.name, `${caller.path} · ${lineText}`, () => selectSymbol(caller)));
        return;
      }

      const { module, path, line } = callerItem;
      callerRoot.append(makeImpactItem(`${module.name} · module scope`, `${path}:${line}`, () => {
        const first = symbolsForModule(module.id)[0];
        if (first) {
          selectSymbol(first);
          return;
        }
        state.module = module.id;
        setView('map');
        renderMap();
        renderResults();
      }));
    });

    const uncertainRefs = state.index.references.filter((reference) => reference.from === symbol.id && (!reference.resolved || reference.confidence === 'heuristic'));
    byId('uncertain-count').textContent = uncertainRefs.length;
    const uncertainRoot = byId('uncertain-refs');
    uncertainRoot.replaceChildren();
    if (!uncertainRefs.length) uncertainRoot.append(el('div', 'impact-empty', 'No unresolved or heuristic references in this symbol.'));
    uncertainRefs.forEach((reference) => {
      const status = reference.confidence === 'heuristic' ? 'heuristic match' : 'unresolved';
      const meta = `${reference.path}:${reference.line} · ${status}`;
      uncertainRoot.append(makeImpactItem(reference.target || 'Unknown target', meta, () => {
        const row = byId('source-code').querySelector(`[data-line="${Number(reference.line)}"]`);
        if (row) {
          byId('source-code').querySelectorAll('.code-line').forEach((line) => line.classList.remove('reference-marked'));
          row.classList.add('reference-marked');
          row.scrollIntoView({ behavior: 'smooth', block: 'center' });
          byId('source-code').focus({ preventScroll: true });
        }
      }, true));
    });
  }

  function svgElement(tag, attrs = {}) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    return node;
  }

  function renderMap() {
    const root = byId('module-map');
    root.replaceChildren();
    const modules = [...state.index.modules].sort((a, b) => String(a.path).localeCompare(String(b.path)));
    const columns = Math.min(5, Math.max(1, Math.ceil(Math.sqrt(modules.length))));
    const cellWidth = 204;
    const cellHeight = 91;
    const width = Math.max(760, columns * cellWidth + 24);
    const rows = Math.ceil(modules.length / columns);
    const height = Math.max(340, rows * cellHeight + 35);
    const svg = svgElement('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'presentation' });
    const positions = new Map();
    modules.forEach((module, index) => {
      const col = index % columns;
      const row = Math.floor(index / columns);
      positions.set(module.id, { x: 15 + col * cellWidth, y: 16 + row * cellHeight });
    });

    const unresolvedCount = modules.reduce((sum, module) => sum + module.imports.filter((edge) => !edge.resolved).length, 0);
    for (const module of modules) {
      const start = positions.get(module.id);
      for (const edge of module.imports) {
        const target = moduleForImport(edge);
        if (target && positions.has(target.id) && target.id !== module.id) {
          const end = positions.get(target.id);
          svg.append(svgElement('path', {
            d: `M ${start.x + 84} ${start.y + 53} C ${start.x + 84} ${start.y + 70}, ${end.x + 84} ${end.y - 12}, ${end.x + 84} ${end.y + 1}`,
            class: `map-edge${edge.resolved ? '' : ' unresolved'}`,
          }));
        } else if (!edge.resolved) {
          svg.append(svgElement('path', {
            d: `M ${start.x + 84} ${start.y + 53} v 12`,
            class: 'map-edge unresolved',
          }));
        }
      }
    }

    for (const module of modules) {
      const point = positions.get(module.id);
      const group = svgElement('g', { class: `map-node${state.module === module.id ? ' selected' : ''}`, transform: `translate(${point.x},${point.y})`, tabindex: '0', role: 'button', 'aria-label': `Open module ${module.name}` });
      group.append(svgElement('rect', { width: 168, height: 53, rx: 7 }));
      group.append(svgElement('circle', { class: 'map-node-dot', cx: 12, cy: 15, r: 3 }));
      const name = svgElement('text', { class: 'map-node-name', x: 21, y: 18 });
      name.textContent = String(module.name || module.id).slice(0, 23) + (String(module.name || module.id).length > 23 ? '…' : '');
      group.append(name);
      const symbolCount = symbolsForModule(module.id).length;
      const meta = svgElement('text', { class: 'map-node-meta', x: 11, y: 39 });
      meta.textContent = `${symbolCount} symbols · ${module.imports.length} imports`;
      group.append(meta);
      const activate = () => selectModule(module);
      group.addEventListener('click', activate);
      group.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          activate();
        }
      });
      svg.append(group);
    }
    if (!modules.length) {
      const message = svgElement('text', { x: 20, y: 36, fill: '#718294', 'font-size': '12' });
      message.textContent = 'No Python modules in this index.';
      svg.append(message);
    }
    root.append(svg);
    byId('map-summary').textContent = `${modules.length} modules · ${modules.reduce((sum, module) => sum + module.imports.filter((edge) => edge.resolved).length, 0)} resolved imports · ${unresolvedCount} unresolved imports`;
    renderModuleSelection();
  }

  function selectModule(module) {
    state.module = module.id;
    renderMap();
    renderResults();
  }

  function renderModuleSelection() {
    const container = byId('module-selection');
    if (!container) return;
    container.replaceChildren();
    const module = moduleById(state.module);
    if (!module) {
      container.append(el('div', 'module-prompt', 'Select a module node to browse its symbols.'));
      return;
    }
    const heading = el('div', 'module-selection-heading');
    const title = el('div', 'module-selection-copy');
    title.append(el('strong', '', module.name));
    title.append(el('span', '', module.path));
    heading.append(title);
    heading.append(el('span', 'module-selection-count', `${symbolsForModule(module.id).length} symbols`));
    container.append(heading);
    const list = el('div', 'module-symbol-list');
    for (const symbol of symbolsForModule(module.id).slice(0, 50)) {
      const button = el('button', 'module-symbol', `${symbol.name}  ·  ${symbol.kind}`);
      button.type = 'button';
      button.addEventListener('click', () => selectSymbol(symbol));
      list.append(button);
    }
    if (!list.childElementCount) list.append(el('span', 'module-prompt', 'This module has no indexed symbols.'));
    container.append(list);
  }

  function initialize(index) {
    state.index = {
      ...index,
      modules: Array.isArray(index.modules) ? index.modules : [],
      symbols: Array.isArray(index.symbols) ? index.symbols : [],
      references: Array.isArray(index.references) ? index.references : [],
    };
    byId('project-name').textContent = index.root || 'Local project';
    byId('root-path').textContent = index.root || 'Indexed Python source';
    byId('page-title').textContent = index.name || 'Repository map';
    byId('module-count').textContent = state.index.modules.length.toLocaleString();
    byId('symbol-count').textContent = state.index.symbols.length.toLocaleString();
    byId('reference-count').textContent = state.index.references.filter((reference) => reference.resolved).length.toLocaleString();
    byId('atlas-version').textContent = index.version || '1';
    byId('index-status').textContent = 'Index ready';
    byId('index-note').textContent = `${state.index.references.filter((reference) => !reference.resolved || reference.confidence === 'heuristic').length.toLocaleString()} unresolved or heuristic references are marked in the index.`;
    renderResults();
    renderMap();
    if (state.index.symbols.length) {
      const first = [...state.index.symbols].sort((a, b) => a.path.localeCompare(b.path) || a.lineno - b.lineno)[0];
      selectSymbol(first);
    }
  }

  document.querySelectorAll('.filter').forEach((button) => button.addEventListener('click', () => {
    state.filter = button.dataset.filter;
    document.querySelectorAll('.filter').forEach((item) => item.classList.toggle('active', item === button));
    renderResults();
  }));
  document.querySelectorAll('.view-tab').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
  byId('search-input').addEventListener('input', (event) => {
    state.query = event.target.value;
    renderResults();
  });
  byId('symbol-location').addEventListener('click', () => {
    byId('source-code').scrollIntoView({ behavior: 'smooth', block: 'center' });
    byId('source-code').focus({ preventScroll: true });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
      event.preventDefault();
      byId('search-input').focus();
    }
    if (event.key === 'Escape' && document.activeElement === byId('search-input')) {
      byId('search-input').value = '';
      state.query = '';
      renderResults();
    }
  });

  fetch('./index.json', { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then(initialize)
    .catch((error) => {
      byId('load-error').hidden = false;
      byId('error-message').textContent = `The local index could not be read (${error.message}).`;
      byId('index-status').textContent = 'Index unavailable';
      byId('project-name').textContent = 'No index loaded';
    });
})();
