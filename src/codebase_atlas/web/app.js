(() => {
  const byId = (id) => document.getElementById(id);
  const state = { index: null, query: '', symbol: null, module: null, route: null, routesQuery: '', view: 'impact', filters: { package: 'all', fileType: 'all', kind: 'all', changed: false } };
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
  const packageForModule = (module) => module?.package || String(module?.id || module?.name || '').split('.')[0] || 'project';
  const fileType = (path) => {
    const suffix = String(path || '').split('.').pop().toLowerCase();
    return suffix ? `.${suffix}` : 'other';
  };

  function changedPaths() {
    const listed = state.index.changed_files || state.index.git?.changed_files || [];
    return new Set(listed.map((item) => typeof item === 'string' ? item : item.path).filter(Boolean));
  }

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
    byId('routes-view').hidden = view !== 'routes';
    byId('view-hint').textContent = view === 'impact'
      ? 'Select a symbol to trace where it is used'
      : view === 'map' ? 'Click a module to browse its symbols' : 'Select an endpoint to inspect its handler';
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
    const changed = changedPaths();
    const all = resultRecords().filter((record) => {
      const module = record.type === 'module' ? record.value : moduleById(record.value.module);
      const path = record.value.path || module?.path || '';
      if (state.filters.package !== 'all' && packageForModule(module) !== state.filters.package) return false;
      if (state.filters.fileType !== 'all' && fileType(path) !== state.filters.fileType) return false;
      if (state.filters.kind === 'module' && record.type !== 'module') return false;
      if (state.filters.kind === 'class' && (record.type !== 'symbol' || record.value.kind !== 'class')) return false;
      if (state.filters.kind === 'function' && (record.type !== 'symbol' || !['function', 'method'].includes(record.value.kind))) return false;
      if (state.filters.kind === 'config' && (record.type !== 'symbol' || record.value.kind !== 'config')) return false;
      if (state.filters.kind === 'route' && (record.type !== 'symbol' || !state.index.routes.some((route) => route.handler === record.value.id))) return false;
      if (state.filters.changed && !(module?.changed || changed.has(path))) return false;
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
      root.append(el('div', 'no-results', query || state.filters.package !== 'all' || state.filters.changed ? 'No symbols or modules match these filters.' : 'No Python symbols were found in this index.'));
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
      const marker = record.type === 'module' ? 'M' : kind === 'class' ? 'C' : kind === 'config' ? '=' : 'ƒ';
      top.append(el('span', `kind-dot ${kind}`, marker));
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
    byId('symbol-kind').classList.toggle('config', symbol.kind === 'config');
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

  function focusSourceLine(line) {
    const source = byId('source-code');
    source.querySelectorAll('.code-line').forEach((row) => row.classList.remove('reference-marked'));
    const row = source.querySelector(`[data-line="${Number(line)}"]`);
    if (row) {
      row.classList.add('reference-marked');
      row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      source.focus({ preventScroll: true });
    }
  }

  function navigateToLocation(path, line, preferredSymbol = null) {
    const symbol = preferredSymbol || state.index.symbols
      .filter((item) => item.path === path && item.lineno <= line && item.end_lineno >= line)
      .sort((left, right) => (right.end_lineno - right.lineno) - (left.end_lineno - left.lineno))[0]
      || state.index.symbols.filter((item) => item.path === path).sort((left, right) => left.lineno - right.lineno)[0];
    if (symbol) {
      selectSymbol(symbol);
      requestAnimationFrame(() => focusSourceLine(line));
      return;
    }
    const module = moduleForPath(path);
    if (module) {
      state.module = module.id;
      setView('map');
      renderMap();
      renderResults();
    }
  }

  function renderImpactList(listId, countId, items, emptyText, renderItem) {
    const root = byId(listId);
    byId(countId).textContent = items.length;
    root.replaceChildren();
    if (!items.length) root.append(el('div', 'impact-empty', emptyText));
    else items.forEach((item) => root.append(renderItem(item)));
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
    renderImpactList('importers', 'importer-count', importerModules, 'No resolved modules import this file.', (module) => {
      const edge = module.imports.find((candidate) => candidate.resolved && moduleForImport(candidate)?.id === selectedModule?.id);
      return makeImpactItem(module.name, `${module.path}:${edge?.line || 1}`, () => navigateToLocation(module.path, edge?.line || 1));
    });

    const symbolById = new Map(state.index.symbols.map((item) => [item.id, item]));
    const references = state.index.references.filter((reference) => reference.resolved && reference.confidence !== 'heuristic');
    const callers = new Map();
    const callees = new Map();
    for (const reference of references) {
      if (reference.to === symbol.id) {
        const key = reference.from || `module:${reference.path}`;
        if (!callers.has(key)) callers.set(key, { symbol: symbolById.get(reference.from), path: reference.path, refs: [] });
        callers.get(key).refs.push(reference);
      }
      if (reference.from === symbol.id) {
        const callee = symbolById.get(reference.to);
        if (!callee) continue;
        if (!callees.has(callee.id)) callees.set(callee.id, { symbol: callee, refs: [] });
        callees.get(callee.id).refs.push(reference);
      }
    }
    const callerItems = [...callers.values()].sort((left, right) => (left.symbol?.path || left.path).localeCompare(right.symbol?.path || right.path)
      || (left.refs[0]?.line || 0) - (right.refs[0]?.line || 0));
    renderImpactList('callers', 'caller-count', callerItems, 'No resolved callers were found for this symbol.', (item) => {
      const ref = item.refs[0];
      const name = item.symbol?.qualname || item.symbol?.name || `${moduleForPath(item.path)?.name || item.path} · module scope`;
      const location = `${item.symbol?.path || item.path}:${ref.line}`;
      return makeImpactItem(name, location, () => navigateToLocation(ref.path, ref.line, item.symbol));
    });

    const calleeItems = [...callees.values()].sort((left, right) => left.symbol.path.localeCompare(right.symbol.path) || left.symbol.lineno - right.symbol.lineno);
    renderImpactList('callees', 'callee-count', calleeItems, 'No statically resolved callees were found for this symbol.', ({ symbol: callee }) =>
      makeImpactItem(callee.qualname || callee.name, symbolLocation(callee), () => navigateToLocation(callee.path, callee.lineno, callee)));

    const callersByTarget = new Map();
    for (const reference of references) {
      if (!reference.from || !reference.to) continue;
      if (!callersByTarget.has(reference.to)) callersByTarget.set(reference.to, []);
      callersByTarget.get(reference.to).push(reference.from);
    }
    const affectedIds = new Set([symbol.id]);
    const pending = [symbol.id];
    while (pending.length) {
      for (const callerId of callersByTarget.get(pending.pop()) || []) {
        if (!affectedIds.has(callerId)) {
          affectedIds.add(callerId);
          pending.push(callerId);
        }
      }
    }
    const affectedRoutes = state.index.routes.filter((route) => affectedIds.has(route.handler));
    renderImpactList('affected-routes', 'affected-route-count', affectedRoutes, 'No indexed HTTP route reaches this symbol.', (route) => {
      const title = `${(route.methods || []).join(', ') || 'HTTP'} ${route.path || route.path_expression || '/'}`;
      return makeImpactItem(title, `${route.handler_name} · ${route.source_path}:${route.lineno}`, () => {
        state.route = route;
        setView('routes');
        renderRoutes();
      });
    });

    const isTestPath = (path) => /(^|\/)(test|tests|testing)(\/|$)|(^|\/)test_[^/]+\.py$|_test\.py$/i.test(path);
    const relatedTests = new Map();
    for (const reference of references) {
      if (!reference.to || !affectedIds.has(reference.to) || !isTestPath(reference.path)) continue;
      const testSymbol = symbolById.get(reference.from);
      const key = `${reference.path}:${testSymbol?.id || '<module>'}`;
      if (!relatedTests.has(key)) relatedTests.set(key, { path: reference.path, symbol: testSymbol, ref: reference });
    }
    const testItems = [...relatedTests.values()].sort((left, right) => left.path.localeCompare(right.path) || left.ref.line - right.ref.line);
    renderImpactList('related-tests', 'related-test-count', testItems, 'No indexed test files call this symbol or its callers.', (item) => {
      const title = item.symbol?.qualname || item.symbol?.name || `${moduleForPath(item.path)?.name || item.path} · test code`;
      return makeImpactItem(title, `${item.path}:${item.ref.line}`, () => navigateToLocation(item.path, item.ref.line, item.symbol));
    });

    const locations = [{ title: 'Definition', path: symbol.path, line: symbol.lineno, symbol }];
    for (const reference of state.index.references) {
      if (reference.from !== symbol.id && reference.to !== symbol.id) continue;
      const caller = symbolById.get(reference.from);
      locations.push({
        title: reference.from === symbol.id ? `Calls ${symbolById.get(reference.to)?.name || reference.target}` : `Called by ${caller?.name || 'module code'}`,
        path: reference.path,
        line: reference.line,
        symbol: reference.from === symbol.id ? symbol : caller,
      });
    }
    const uniqueLocations = [...new Map(locations.map((item) => [`${item.path}:${item.line}`, item])).values()]
      .sort((left, right) => left.path.localeCompare(right.path) || left.line - right.line);
    renderImpactList('source-locations', 'source-location-count', uniqueLocations, 'No source locations are available.', (item) =>
      makeImpactItem(item.title, `${item.path}:${item.line}`, () => navigateToLocation(item.path, item.line, item.symbol)));

    const uncertainRefs = state.index.references.filter((reference) => reference.from === symbol.id && (!reference.resolved || reference.confidence === 'heuristic'));
    renderImpactList('uncertain-refs', 'uncertain-count', uncertainRefs, 'No unresolved or heuristic references in this symbol.', (reference) => {
      const status = reference.confidence === 'heuristic' ? 'heuristic match' : 'unresolved';
      const meta = `${reference.path}:${reference.line} · ${status}`;
      return makeImpactItem(reference.target || 'Unknown target', meta, () => focusSourceLine(reference.line), true);
    });
  }

  function routeHandler(route) {
    return state.index.symbols.find((symbol) => symbol.id === route.handler) || null;
  }

  function routeCallees(handler) {
    if (!handler) return [];
    const callees = new Map();
    for (const reference of state.index.references) {
      if (reference.from !== handler.id || !reference.resolved || reference.confidence === 'heuristic') continue;
      const callee = state.index.symbols.find((symbol) => symbol.id === reference.to);
      if (callee) callees.set(callee.id, callee);
    }
    return [...callees.values()].sort((left, right) => left.path.localeCompare(right.path) || left.lineno - right.lineno);
  }

  function routeMatches(route, query) {
    const searchable = [
      route.framework,
      ...(route.methods || []),
      route.path,
      route.path_expression,
      route.handler_name,
      route.source_path,
      ...(route.prefixes || []),
    ].filter(Boolean).join(' ').toLowerCase();
    return searchable.includes(query);
  }

  function renderRouteDetail(route) {
    const root = byId('route-detail');
    root.replaceChildren();
    if (!route) {
      root.append(el('div', 'route-empty', 'Select a route to inspect its handler and local callees.'));
      return;
    }

    const header = el('div', 'route-detail-heading');
    const heading = el('div', 'route-detail-title');
    heading.append(el('span', 'route-framework', route.framework || 'HTTP'));
    heading.append(el('h3', '', route.resolved ? (route.path || '/') : 'Unresolved route path'));
    header.append(heading);
    const methods = el('div', 'route-methods');
    for (const method of route.methods || []) methods.append(el('span', 'route-method', method));
    header.append(methods);
    root.append(header);

    if (!route.resolved) {
      root.append(el('p', 'route-unresolved', `Dynamic path expression: ${route.path_expression || 'could not be resolved statically'}`));
    }
    const location = `${route.source_path || 'Unknown source'}:${route.lineno || 1}`;
    if (route.prefixes?.length) root.append(el('p', 'route-prefixes', `Literal prefixes: ${route.prefixes.join(', ')}`));

    const handler = routeHandler(route);
    const handlerSection = el('section', 'route-section');
    handlerSection.append(el('h4', '', 'Handler'));
    if (handler) {
      const button = el('button', 'route-link', handler.qualname || handler.name || route.handler_name || 'Open handler source');
      button.type = 'button';
      button.addEventListener('click', () => selectSymbol(handler));
      handlerSection.append(button);
      handlerSection.append(el('p', 'route-location', symbolLocation(handler)));
    } else {
      handlerSection.append(el('p', 'route-location', `${route.handler_name || 'Handler not indexed'} · ${location}`));
    }
    root.append(handlerSection);

    const callees = routeCallees(handler);
    const calleesSection = el('section', 'route-section');
    calleesSection.append(el('h4', 'route-callees-title', `Local callees · ${callees.length}`));
    const list = el('div', 'route-callees');
    for (const callee of callees) {
      const button = el('button', 'route-callee', callee.qualname || callee.name);
      button.type = 'button';
      button.append(el('span', 'route-location', `${callee.path}:${callee.lineno}`));
      button.addEventListener('click', () => selectSymbol(callee));
      list.append(button);
    }
    if (!callees.length) list.append(el('p', 'route-empty-small', 'No statically resolved local calls from this handler.'));
    calleesSection.append(list);
    root.append(calleesSection);
  }

  function renderRoutes() {
    const root = byId('route-list');
    const query = state.routesQuery.trim().toLowerCase();
    const routes = [...state.index.routes].filter((route) => !query || routeMatches(route, query));
    routes.sort((left, right) => String(left.path || left.path_expression || '').localeCompare(String(right.path || right.path_expression || ''))
      || String(left.source_path).localeCompare(String(right.source_path)) || (left.lineno || 0) - (right.lineno || 0));
    if (state.route && !routes.includes(state.route)) state.route = null;
    root.replaceChildren();
    if (!routes.length) {
      root.append(el('div', 'route-empty', query ? 'No routes match this search.' : 'No statically discoverable FastAPI or Flask routes were found.'));
      renderRouteDetail(null);
      return;
    }

    for (const route of routes) {
      const button = el('button', `route-item${state.route === route ? ' active' : ''}${route.resolved ? '' : ' unresolved'}`);
      button.type = 'button';
      const top = el('span', 'route-item-top');
      top.append(el('span', 'route-framework', route.framework || 'HTTP'));
      for (const method of route.methods || []) top.append(el('span', 'route-method', method));
      button.append(top);
      button.append(el('span', 'route-item-path', route.resolved ? (route.path || '/') : 'Unresolved route path'));
      if (!route.resolved) button.append(el('span', 'route-item-expression', route.path_expression || 'Dynamic path expression'));
      button.append(el('span', 'route-item-handler', route.handler_name || 'Unknown handler'));
      button.append(el('span', 'route-item-location', `${route.source_path || 'Unknown source'}:${route.lineno || 1}`));
      button.addEventListener('click', () => {
        state.route = route;
        renderRoutes();
      });
      root.append(button);
    }
    renderRouteDetail(state.route);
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

  function fillFilter(select, values, allLabel) {
    select.replaceChildren(new Option(allLabel, 'all'));
    values.forEach((value) => select.add(new Option(value, value)));
  }

  function initialize(index) {
    state.index = {
      ...index,
      modules: Array.isArray(index.modules) ? index.modules : [],
      symbols: Array.isArray(index.symbols) ? index.symbols : [],
      references: Array.isArray(index.references) ? index.references : [],
      routes: Array.isArray(index.routes) ? index.routes : [],
      changed_files: Array.isArray(index.changed_files) ? index.changed_files : [],
    };
    fillFilter(byId('package-filter'), [...new Set(state.index.modules.map(packageForModule))].sort(), 'All packages');
    fillFilter(byId('file-type-filter'), [...new Set(state.index.modules.map((module) => fileType(module.path)))].sort(), 'All file types');
    fillFilter(byId('kind-filter'), ['class', 'function', 'config', 'route', 'module'], 'All symbols and modules');
    const hasRevisionChanges = Boolean(index.git_revision)
      && (Array.isArray(index.changed_files) || state.index.modules.some((module) => Object.prototype.hasOwnProperty.call(module, 'changed')));
    byId('changed-filter-wrap').hidden = !hasRevisionChanges;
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
    renderRoutes();
    if (state.index.symbols.length) {
      const first = [...state.index.symbols].sort((a, b) => a.path.localeCompare(b.path) || a.lineno - b.lineno)[0];
      selectSymbol(first);
    }
  }

  byId('package-filter').addEventListener('change', (event) => { state.filters.package = event.target.value; renderResults(); });
  byId('file-type-filter').addEventListener('change', (event) => { state.filters.fileType = event.target.value; renderResults(); });
  byId('kind-filter').addEventListener('change', (event) => { state.filters.kind = event.target.value; renderResults(); });
  byId('changed-filter').addEventListener('change', (event) => { state.filters.changed = event.target.checked; renderResults(); });
  document.querySelectorAll('.view-tab').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
  byId('search-input').addEventListener('input', (event) => {
    state.query = event.target.value;
    renderResults();
  });
  byId('routes-search').addEventListener('input', (event) => {
    state.routesQuery = event.target.value;
    renderRoutes();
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
