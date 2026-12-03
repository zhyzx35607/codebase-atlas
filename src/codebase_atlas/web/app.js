(() => {
  const byId = (id) => document.getElementById(id);
  const state = { index: null, filter: 'all', query: '', symbol: null, module: null, route: null, routesMethod: '', routesPath: '', view: 'impact', package: '', mapSymbol: null, historyRequest: 0, commitRequest: 0, configuration: null, configurationHit: null, configurationQuery: '' };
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
    byId('routes-view').hidden = view !== 'routes';
    byId('history-view').hidden = view !== 'history';
    byId('configuration-view').hidden = view !== 'configuration';
    if (view === 'map' && state.index) renderMap();
    byId('view-hint').textContent = view === 'impact'
      ? 'Select a symbol to trace where it is used'
      : view === 'map' ? 'Filter packages and select a module to explore dependencies'
        : view === 'routes' ? 'Select an endpoint to inspect its handler'
          : view === 'history' ? 'Inspect commits, diffs, and line ownership' : 'Search for a setting to inspect its definitions and uses';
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
    const historyLink = el('button', 'history-link', 'History & blame');
    historyLink.type = 'button';
    historyLink.addEventListener('click', () => showHistory(symbol.path, symbol.start_lineno || symbol.lineno, symbol.end_lineno || symbol.lineno, symbol.qualname || symbol.name));
    byId('symbol-heading-history')?.remove();
    historyLink.id = 'symbol-heading-history';
    byId('symbol-heading-actions').append(historyLink);
    renderSource(symbol);
    renderImpact(symbol);
    setView('impact');
    renderResults();
  }

  function renderSource(symbol, root = byId('source-code')) {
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

  function showHistory(path, start, end, label) {
    state.commitRequest += 1;
    byId('history-context').textContent = `${label} · ${path}${start ? `:${start}${end && end !== start ? `–${end}` : ''}` : ''}`;
    byId('history-status').textContent = 'Loading Git history…';
    byId('history-commit-count').textContent = '…';
    byId('history-blame-range').textContent = '';
    byId('history-commits').replaceChildren();
    byId('history-blame').replaceChildren();
    byId('commit-detail').hidden = true;
    setView('history');
    const requestId = ++state.historyRequest;
    const params = new URLSearchParams({ path, limit: '20' });
    if (start) params.set('start', String(start));
    if (end) params.set('end', String(end));
    fetch(`/api/history?${params}`, { cache: 'no-store' })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((result) => {
        if (requestId !== state.historyRequest) return;
        if (!result.available) {
          showUnavailableHistory(result.reason || 'Git history is unavailable for this directory.');
          return;
        }
        byId('history-status').textContent = result.reason || 'Recent commits and line ownership from this Git repository.';
        renderHistoryCommits(result.commits || []);
        renderBlame(result.blame || []);
      })
      .catch((error) => {
        if (requestId !== state.historyRequest) return;
        showUnavailableHistory(`Could not load Git history (${error.message}).`);
      });
  }

  function showUnavailableHistory(message) {
    byId('history-status').textContent = message;
    byId('history-commit-count').textContent = '0';
    byId('history-commits').replaceChildren(el('div', 'history-empty', message));
    byId('history-blame').replaceChildren(el('div', 'history-empty', 'Line blame is unavailable.'));
    byId('history-blame-range').textContent = '';
  }

  function renderHistoryCommits(commits) {
    const root = byId('history-commits');
    root.replaceChildren();
    byId('history-commit-count').textContent = String(commits.length);
    if (!commits.length) {
      root.append(el('div', 'history-empty', 'No commits found for this file.'));
      return;
    }
    for (const commit of commits) {
      const button = el('button', 'history-commit');
      button.type = 'button';
      const top = el('span', 'history-commit-top');
      top.append(el('span', 'commit-hash', commit.short_hash || String(commit.hash || '').slice(0, 8)));
      top.append(el('span', 'commit-date', commit.date || 'Unknown date'));
      button.append(top);
      button.append(el('span', 'history-commit-subject', commit.subject || '(no commit message)'));
      button.append(el('span', 'history-commit-author', commit.author || 'Unknown author'));
      const files = Array.isArray(commit.files) ? commit.files : [];
      if (files.length) button.append(el('span', 'history-commit-files', files.map((file) => typeof file === 'string' ? file : file.path).filter(Boolean).join(' · ')));
      button.addEventListener('click', () => loadCommit(commit.hash || commit.short_hash));
      root.append(button);
    }
  }

  function renderBlame(lines) {
    const root = byId('history-blame');
    root.replaceChildren();
    byId('history-blame-range').textContent = lines.length ? `${lines[0].line}–${lines[lines.length - 1].line}` : '';
    if (!lines.length) {
      root.append(el('div', 'history-empty', 'No blame lines were returned for this selection.'));
      return;
    }
    for (const entry of lines) {
      const row = el('div', 'blame-line');
      row.append(el('span', 'blame-number', String(entry.line)));
      const copy = el('div', 'blame-copy');
      const meta = el('div', 'blame-meta');
      const commit = el('button', 'blame-commit', entry.short_hash || String(entry.hash || '').slice(0, 8));
      commit.type = 'button';
      commit.addEventListener('click', () => loadCommit(entry.hash || entry.short_hash));
      meta.append(commit, el('span', 'blame-author', entry.author || 'Unknown author'), el('span', 'blame-date', entry.date || ''));
      copy.append(meta, el('pre', 'blame-text', entry.text || ''));
      row.append(copy);
      root.append(row);
    }
  }

  function loadCommit(hash) {
    if (!hash) return;
    const detail = byId('commit-detail');
    detail.hidden = false;
    detail.replaceChildren(el('div', 'history-empty', 'Loading commit diff…'));
    detail.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    const requestId = ++state.commitRequest;
    fetch(`/api/commit?${new URLSearchParams({ hash })}`, { cache: 'no-store' })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((result) => {
        if (requestId !== state.commitRequest) return;
        if (!result.available) {
          detail.replaceChildren(el('div', 'history-empty', result.reason || 'Commit details are unavailable.'));
          return;
        }
        renderCommitDetail(result.commit);
      })
      .catch((error) => {
        if (requestId !== state.commitRequest) return;
        detail.replaceChildren(el('div', 'history-empty', `Could not load commit diff (${error.message}).`));
      });
  }

  function renderCommitDetail(commit) {
    const root = byId('commit-detail');
    root.replaceChildren();
    root.hidden = false;
    const heading = el('div', 'commit-detail-heading');
    const copy = el('div', 'commit-detail-copy');
    copy.append(el('h3', '', commit.subject || '(no commit message)'));
    copy.append(el('p', '', `${commit.short_hash || String(commit.hash || '').slice(0, 8)} · ${commit.author || 'Unknown author'} · ${commit.date || 'Unknown date'}`));
    heading.append(copy);
    root.append(heading);
    const files = Array.isArray(commit.files) ? commit.files : [];
    if (!files.length) {
      root.append(el('div', 'history-empty', 'This commit has no file patches available.'));
      return;
    }
    for (const file of files) {
      const section = el('details', 'diff-file');
      section.open = true;
      const summary = el('summary', 'diff-file-summary');
      summary.append(el('span', 'diff-file-path', file.path || 'Unknown file'));
      summary.append(el('span', 'diff-file-meta', `${file.status || 'modified'} · +${file.additions ?? 0} −${file.deletions ?? 0}`));
      section.append(summary);
      const patch = String(file.patch || '');
      if (patch) {
        const pre = el('pre', 'diff-patch');
        for (const line of patch.split('\n')) {
          const row = el('span', 'diff-line', line || ' ');
          if (line.startsWith('+') && !line.startsWith('+++')) row.classList.add('added');
          if (line.startsWith('-') && !line.startsWith('---')) row.classList.add('removed');
          pre.append(row);
        }
        section.append(pre);
      } else {
        section.append(el('p', 'history-empty', 'Diff content is unavailable for this file.'));
      }
      root.append(section);
    }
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

  function routeUncertainCalls(handler) {
    if (!handler) return [];
    return state.index.references
      .filter((reference) => reference.from === handler.id && (!reference.resolved || reference.confidence === 'heuristic'))
      .sort((left, right) => String(left.path).localeCompare(String(right.path)) || left.line - right.line);
  }

  function renderRouteFilters() {
    const select = byId('route-method-filter');
    const methods = [...new Set(state.index.routes.flatMap((route) => route.methods || []))].sort();
    select.replaceChildren(new Option('All methods', ''));
    for (const method of methods) select.append(new Option(method, method));
    select.value = state.routesMethod;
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
    root.append(el('p', 'route-declaration-location', `Handler definition · ${location}`));
    if (route.prefixes?.length) root.append(el('p', 'route-prefixes', `Literal prefixes: ${route.prefixes.join(', ')}`));

    const historyButton = el('button', 'history-link route-history-link', 'View file history & blame');
    historyButton.type = 'button';
    historyButton.addEventListener('click', () => showHistory(route.source_path, route.lineno || 1, route.lineno || 1, `${route.methods?.join(', ') || 'Route'} ${route.path || route.path_expression || ''}`));
    root.append(historyButton);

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

    const uncertainCalls = routeUncertainCalls(handler);
    const uncertainSection = el('section', 'route-section');
    uncertainSection.append(el('h4', '', `Unresolved / heuristic calls · ${uncertainCalls.length}`));
    const uncertainList = el('div', 'route-callees');
    for (const reference of uncertainCalls) {
      const callee = state.index.symbols.find((symbol) => symbol.id === reference.to);
      const status = reference.confidence === 'heuristic' ? 'Heuristic match' : 'Unresolved call';
      const title = reference.target || 'Unknown target';
      if (callee && reference.confidence === 'heuristic') {
        const button = el('button', 'route-callee uncertain-call');
        button.type = 'button';
        button.append(el('span', '', `${title} · ${status}`));
        button.append(el('span', 'route-location', `${callee.path}:${callee.lineno} · ${reference.path}:${reference.line}`));
        button.addEventListener('click', () => selectSymbol(callee));
        uncertainList.append(button);
      } else {
        const item = el('div', 'route-call-unknown');
        item.append(el('span', '', `${title} · ${status}`));
        item.append(el('span', 'route-location', `${reference.path}:${reference.line}`));
        uncertainList.append(item);
      }
    }
    if (!uncertainCalls.length) uncertainList.append(el('p', 'route-empty-small', 'No unresolved or heuristic calls from this handler.'));
    uncertainSection.append(uncertainList);
    root.append(uncertainSection);
  }

  function renderRoutes() {
    const root = byId('route-list');
    const pathFilter = state.routesPath.trim().toLowerCase();
    const routes = [...state.index.routes].filter((route) => {
      if (state.routesMethod && !(route.methods || []).includes(state.routesMethod)) return false;
      const path = String(route.path || route.path_expression || '').toLowerCase();
      return !pathFilter || path.includes(pathFilter);
    });
    routes.sort((left, right) => String(left.path || left.path_expression || '').localeCompare(String(right.path || right.path_expression || ''))
      || (left.methods || []).join(',').localeCompare((right.methods || []).join(','))
      || String(left.handler_name).localeCompare(String(right.handler_name))
      || String(left.source_path).localeCompare(String(right.source_path)) || (left.lineno || 0) - (right.lineno || 0));
    if (state.route && !routes.includes(state.route)) state.route = null;
    root.replaceChildren();
    if (!routes.length) {
      const hasFilters = Boolean(state.routesMethod || pathFilter);
      root.append(el('div', 'route-empty', hasFilters ? 'No endpoints match these filters.' : 'No statically discoverable FastAPI or Flask endpoints were found.'));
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

  function configurationName(configuration) {
    return configuration.name || configuration.key || 'Unnamed setting';
  }

  function configurationMatches(configuration, query) {
    const name = configurationName(configuration).toLowerCase();
    const locations = [...(configuration.definitions || []), ...(configuration.uses || [])]
      .map((hit) => `${hit.path || ''} ${hit.kind || ''} ${hit.language || ''}`)
      .join(' ').toLowerCase();
    return `${name} ${locations}`.includes(query);
  }

  function renderConfigurations() {
    const root = byId('configuration-list');
    const query = state.configurationQuery.trim().toLowerCase();
    const configurations = state.index.configurations.filter((item) => configurationMatches(item, query));
    if (!configurations.includes(state.configuration)) state.configuration = null;
    root.replaceChildren();
    if (!configurations.length) {
      root.append(el('div', 'configuration-empty', query ? 'No settings match this search.' : 'No configuration settings were found in this scan.'));
      renderConfigurationDetail(null);
      return;
    }

    for (const configuration of configurations) {
      const definitions = configuration.definitions || [];
      const uses = configuration.uses || [];
      const button = el('button', `configuration-item${state.configuration === configuration ? ' active' : ''}`);
      button.type = 'button';
      button.append(el('span', 'configuration-item-name', configurationName(configuration)));
      button.append(el('span', 'configuration-item-meta', `${definitions.length} definition${definitions.length === 1 ? '' : 's'} · ${uses.length} use${uses.length === 1 ? '' : 's'}`));
      button.addEventListener('click', () => {
        state.configuration = configuration;
        state.configurationHit = definitions[0] || uses[0] || null;
        renderConfigurations();
      });
      root.append(button);
    }
    renderConfigurationDetail(state.configuration);
  }

  function renderConfigurationDetail(configuration) {
    const root = byId('configuration-detail');
    root.replaceChildren();
    if (!configuration) {
      root.append(el('div', 'configuration-empty', 'Select a setting to inspect its definitions and uses.'));
      return;
    }

    const definitions = configuration.definitions || [];
    const uses = configuration.uses || [];
    const header = el('div', 'configuration-detail-heading');
    const title = el('div');
    title.append(el('h3', '', configurationName(configuration)));
    title.append(el('p', '', `${definitions.length} definition${definitions.length === 1 ? '' : 's'} · ${uses.length} use${uses.length === 1 ? '' : 's'}`));
    header.append(title);
    root.append(header);

    const columns = el('div', 'configuration-hit-columns');
    const sections = [
      { title: 'Definitions', hits: definitions },
      { title: 'Uses', hits: uses },
    ];
    for (const section of sections) {
      const sectionRoot = el('section', 'configuration-hit-section');
      sectionRoot.append(el('h4', '', section.title));
      if (!section.hits.length) {
        sectionRoot.append(el('p', 'configuration-empty-small', `No ${section.title.toLowerCase()} found.`));
      }
      for (const hit of section.hits) {
        const button = el('button', `configuration-hit${state.configurationHit === hit ? ' active' : ''}`);
        button.type = 'button';
        button.append(el('span', 'configuration-hit-location', `${hit.path || 'Unknown file'}:${hit.line || 1}`));
        button.append(el('span', 'configuration-hit-kind', hit.kind || hit.language || section.title.slice(0, -1)));
        if (section.title === 'Definitions' && hit.default !== undefined && hit.default !== null && hit.default !== '') {
          button.append(el('span', 'configuration-hit-default', `Default: ${hit.default}`));
        }
        button.addEventListener('click', () => {
          state.configurationHit = hit;
          renderConfigurationDetail(configuration);
        });
        sectionRoot.append(button);
      }
      columns.append(sectionRoot);
    }
    root.append(columns);

    if (!state.configurationHit || (!definitions.includes(state.configurationHit) && !uses.includes(state.configurationHit))) {
      state.configurationHit = definitions[0] || uses[0] || null;
    }
    const hit = state.configurationHit;
    if (!hit) return;

    const source = el('section', 'configuration-source');
    const sourceHeading = el('div', 'configuration-source-heading');
    sourceHeading.append(el('h4', '', 'Source excerpt'));
    sourceHeading.append(el('span', '', `${hit.path || 'Unknown file'}:${hit.line || 1}`));
    source.append(sourceHeading);
    if (hit.comment) source.append(el('p', 'configuration-comment', hit.comment));
    const code = el('div', 'configuration-code');
    const excerpt = String(hit.source || '').replace(/\r\n/g, '\n').split('\n');
    const start = Number(hit.source_start_line || hit.line) || 1;
    excerpt.forEach((line, index) => {
      const row = el('div', 'configuration-code-line');
      if (start + index === Number(hit.line)) row.classList.add('highlight');
      row.append(el('span', 'configuration-line-number', String(start + index)));
      row.append(el('span', 'configuration-code-text', line || ' '));
      code.append(row);
    });
    if (!hit.source) code.append(el('div', 'configuration-source-empty', 'No source excerpt was stored for this location.'));
    source.append(code);
    root.append(source);
  }

  function svgElement(tag, attrs = {}) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    return node;
  }

  function architectureGraph() {
    if (state.index.architecture) return state.index.architecture;
    const nodes = state.index.modules.map((module) => ({
      ...module,
      package: module.path.endsWith('__init__.py') ? module.id : module.id.split('.').slice(0, -1).join('.') || '(root)',
      symbols: symbolsForModule(module.id),
    }));
    const edges = new Map();
    function addEdge(source, target, kind) {
      if (!source || !target || source === target) return;
      const key = JSON.stringify([source, target]);
      if (!edges.has(key)) edges.set(key, { source, target, kinds: [], count: 0 });
      const edge = edges.get(key);
      if (!edge.kinds.includes(kind)) edge.kinds.push(kind);
      edge.count += 1;
    }
    for (const module of state.index.modules) {
      for (const edge of module.imports || []) {
        if (edge.resolved) addEdge(module.id, moduleForImport(edge)?.id, 'import');
      }
    }
    const symbols = new Map(state.index.symbols.map((symbol) => [symbol.id, symbol]));
    for (const reference of state.index.references) {
      if (!reference.resolved || reference.confidence === 'heuristic') continue;
      addEdge(symbols.get(reference.from)?.module || moduleForPath(reference.path)?.id, symbols.get(reference.to)?.module, 'reference');
    }
    return { nodes, edges: [...edges.values()] };
  }

  function visibleGraph() {
    const graph = architectureGraph();
    const nodes = graph.nodes.filter((node) => !state.package || node.package === state.package || node.package.startsWith(state.package + '.'));
    const ids = new Set(nodes.map((node) => node.id));
    return { nodes, edges: graph.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target)) };
  }

  function renderMap() {
    const root = byId('module-map');
    root.replaceChildren();
    const { nodes, edges } = visibleGraph();
    const packages = [...new Set(nodes.map((node) => node.package))].sort();
    const columns = Math.min(3, Math.max(1, packages.length));
    const positions = new Map();
    const clusters = [];
    let rowY = 18;
    for (let row = 0; row < packages.length; row += columns) {
      let rowHeight = 0;
      packages.slice(row, row + columns).forEach((name, col) => {
        const members = nodes.filter((node) => node.package === name).sort((a, b) => a.id.localeCompare(b.id));
        const x = 18 + col * 288;
        const height = 50 + members.length * 76;
        rowHeight = Math.max(rowHeight, height);
        clusters.push({ name, x, y: rowY, height });
        members.forEach((node, index) => positions.set(node.id, { x: x + 14, y: rowY + 38 + index * 76 }));
      });
      rowY += rowHeight + 28;
    }
    const width = Math.max(760, columns * 288 + 10);
    const height = Math.max(340, rowY);
    const svg = svgElement('svg', { xmlns: SVG_NS, width, height, viewBox: '0 0 ' + width + ' ' + height, 'aria-label': 'Package architecture diagram' });
    const defs = svgElement('defs');
    const marker = svgElement('marker', { id: 'map-arrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse' });
    marker.append(svgElement('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: 'context-stroke' }));
    defs.append(marker);
    svg.append(defs);
    for (const cluster of clusters) {
      svg.append(svgElement('rect', { class: 'map-cluster', x: cluster.x, y: cluster.y, width: 270, height: cluster.height, rx: 10 }));
      const label = svgElement('text', { class: 'map-cluster-name', x: cluster.x + 14, y: cluster.y + 23 });
      label.textContent = cluster.name;
      svg.append(label);
    }
    const selectedVisible = nodes.some((node) => node.id === state.module);
    const related = new Set([state.module]);
    for (const edge of edges) {
      if (edge.source === state.module) related.add(edge.target);
      if (edge.target === state.module) related.add(edge.source);
    }
    for (const edge of edges) {
      const start = positions.get(edge.source);
      const end = positions.get(edge.target);
      const outgoing = edge.source === state.module;
      const incoming = edge.target === state.module;
      const sx = start.x + (end.x >= start.x ? 240 : 0);
      const ex = end.x + (end.x > start.x ? 0 : 240);
      const bend = start.x === end.x ? sx + 29 : (sx + ex) / 2;
      const d = 'M ' + sx + ' ' + (start.y + 28) + ' C ' + bend + ' ' + (start.y + 28) + ', ' + bend + ' ' + (end.y + 28) + ', ' + ex + ' ' + (end.y + 28);
      const path = svgElement('path', { d, class: 'map-edge' + (outgoing ? ' outgoing' : incoming ? ' incoming' : selectedVisible ? ' dimmed' : ''), 'marker-end': 'url(#map-arrow)', 'data-source': edge.source, 'data-target': edge.target, fill: 'none' });
      const title = svgElement('title');
      title.textContent = edge.source + ' → ' + edge.target + ' (' + edge.kinds.join(', ') + ', ' + edge.count + ')';
      path.append(title);
      svg.append(path);
    }
    for (const module of nodes) {
      const point = positions.get(module.id);
      const group = svgElement('g', { class: 'map-node' + (state.module === module.id ? ' selected' : '') + (selectedVisible && !related.has(module.id) ? ' dimmed' : ''), transform: 'translate(' + point.x + ',' + point.y + ')', tabindex: '0', role: 'button', 'aria-label': 'Open source for ' + module.name, 'data-module': module.id });
      group.append(svgElement('rect', { width: 240, height: 56, rx: 7 }));
      group.append(svgElement('circle', { class: 'map-node-dot', cx: 12, cy: 17, r: 3 }));
      const title = svgElement('title');
      title.textContent = module.id + ' · ' + module.path;
      group.append(title);
      const name = svgElement('text', { class: 'map-node-name', x: 21, y: 20 });
      name.textContent = String(module.name || module.id).slice(0, 31) + (String(module.name || module.id).length > 31 ? '…' : '');
      group.append(name);
      const meta = svgElement('text', { class: 'map-node-meta', x: 11, y: 41 });
      meta.textContent = module.symbols.length + ' symbols · ' + edges.filter((edge) => edge.source === module.id).length + ' dependencies';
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
    if (!nodes.length) {
      const message = svgElement('text', { x: 20, y: 36, fill: '#718294', 'font-size': '12' });
      message.textContent = 'No Python modules in this package.';
      svg.append(message);
    }
    root.append(svg);
    byId('map-summary').textContent = nodes.length + ' modules · ' + packages.length + ' packages · ' + edges.length + ' dependencies';
    renderModuleSelection();
  }

  function selectModule(module) {
    state.module = module.id;
    state.mapSymbol = null;
    renderMap();
    renderResults();
  }

  function renderModuleSelection() {
    const container = byId('module-selection');
    container.replaceChildren();
    const module = visibleGraph().nodes.find((node) => node.id === state.module);
    if (!module) {
      container.append(el('div', 'module-prompt', 'Select a module node to read source and highlight dependencies.'));
      return;
    }
    const symbols = [...module.symbols].sort((a, b) => a.lineno - b.lineno);
    const selected = symbols.find((symbol) => symbol.id === state.mapSymbol) || symbols[0];
    const heading = el('div', 'module-selection-heading');
    const title = el('div', 'module-selection-copy');
    title.append(el('strong', '', selected ? module.name + ' · ' + (selected.qualname || selected.name) : module.name));
    title.append(el('span', 'map-source-location', module.path + ':' + (selected?.lineno || 1)));
    heading.append(title);
    if (selected) {
      const impact = el('button', 'module-symbol', 'Explore symbol impact ↗');
      impact.type = 'button';
      impact.addEventListener('click', () => selectSymbol(selected));
      heading.append(impact);
    }
    container.append(heading);
    const historyButton = el('button', 'history-link module-history-link', 'View file history & blame');
    historyButton.type = 'button';
    historyButton.addEventListener('click', () => showHistory(module.path, null, null, module.name));
    container.append(historyButton);
    const list = el('div', 'module-symbol-list');
    for (const symbol of symbols) {
      const button = el('button', 'module-symbol' + (symbol === selected ? ' active' : ''), symbol.name + ' · L' + symbol.lineno);
      button.type = 'button';
      button.dataset.symbol = symbol.id;
      button.addEventListener('click', () => {
        state.mapSymbol = symbol.id;
        renderModuleSelection();
      });
      list.append(button);
    }
    container.append(list);
    const source = el('div', 'source-code map-source-code');
    source.id = 'map-source-code';
    source.tabIndex = 0;
    source.setAttribute('aria-label', 'Selected module source');
    renderSource(selected || { source: module.source, lineno: 1 }, source);
    container.append(source);
  }

  function downloadMap(contents, extension, type) {
    const url = URL.createObjectURL(new Blob([contents], { type }));
    const link = el('a');
    link.href = url;
    link.download = 'architecture.' + extension;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportMermaid() {
    const { nodes, edges } = visibleGraph();
    const ids = new Map(nodes.map((node, index) => [node.id, 'm' + index]));
    const label = (text) => String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const lines = ['flowchart LR'];
    const packages = [...new Set(nodes.map((node) => node.package))].sort();
    packages.forEach((name, index) => {
      lines.push('  subgraph p' + index + '["' + label(name) + '"]');
      nodes.filter((node) => node.package === name).forEach((node) => lines.push('    ' + ids.get(node.id) + '["' + label(node.id) + '"]'));
      lines.push('  end');
    });
    edges.forEach((edge) => lines.push('  ' + ids.get(edge.source) + ' --> ' + ids.get(edge.target)));
    downloadMap(lines.join(String.fromCharCode(10)) + String.fromCharCode(10), 'mmd', 'text/plain');
  }

  function exportSvg() {
    const svg = byId('module-map').querySelector('svg').cloneNode(true);
    const style = svgElement('style');
    style.textContent = '.map-cluster{fill:#f0f5f8;stroke:#dbe4e9}.map-cluster-name{font:600 12px sans-serif;fill:#526b7c}.map-node rect{fill:#fff;stroke:#a6bcc9}.map-node-name{font:600 10px sans-serif;fill:#263c4c}.map-node-meta{font:9px monospace;fill:#718294}.map-node-dot{fill:#49a99d}.map-node.selected rect{fill:#edf8f6;stroke:#247b71;stroke-width:2}.map-edge{stroke:#789eaa;stroke-width:1.3;fill:none}.map-edge.outgoing{stroke:#13877b;stroke-width:2.5}.map-edge.incoming{stroke:#7853ba;stroke-width:2.5}.dimmed{opacity:.22}';
    svg.prepend(style);
    downloadMap(new XMLSerializer().serializeToString(svg), 'svg', 'image/svg+xml');
  }

  function initialize(index) {
    const configurationIndex = index.default_view === 'configuration';
    state.index = {
      ...index,
      modules: Array.isArray(index.modules) ? index.modules : [],
      symbols: Array.isArray(index.symbols) ? index.symbols : [],
      references: Array.isArray(index.references) ? index.references : [],
      routes: Array.isArray(index.routes) ? index.routes : [],
      configurations: Array.isArray(index.configurations) ? index.configurations : [],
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
    const packages = new Set();
    architectureGraph().nodes.forEach((node) => {
      const parts = node.package.split('.');
      parts.forEach((_, index) => packages.add(parts.slice(0, index + 1).join('.')));
    });
    [...packages].sort().forEach((name) => {
      const option = el('option', '', name);
      option.value = name;
      byId('map-package').append(option);
    });
    if (configurationIndex) {
      byId('index-note').textContent = 'Values that look secret are masked in this report.';
      const definitionCount = state.index.configurations.reduce((total, item) => total + item.definitions.length, 0);
      const useCount = state.index.configurations.reduce((total, item) => total + item.uses.length, 0);
      byId('module-count').textContent = state.index.configurations.length.toLocaleString();
      byId('symbol-count').textContent = definitionCount.toLocaleString();
      byId('reference-count').textContent = useCount.toLocaleString();
      document.querySelectorAll('.metric-label').forEach((label, index) => {
        label.textContent = ['Settings', 'Definitions', 'Code reads'][index];
      });
      document.querySelectorAll('.search-wrap, .filter-row, .result-meta, #search-results').forEach((element) => {
        element.hidden = true;
      });
    }
    renderResults();
    renderMap();
    renderRouteFilters();
    renderRoutes();
    renderConfigurations();
    if (state.index.symbols.length) {
      const first = [...state.index.symbols].sort((a, b) => a.path.localeCompare(b.path) || a.lineno - b.lineno)[0];
      selectSymbol(first);
    }
    if (configurationIndex) setView('configuration');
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
  byId('map-package').addEventListener('change', (event) => {
    state.package = event.target.value;
    if (!visibleGraph().nodes.some((node) => node.id === state.module)) state.module = null;
    renderMap();
  });
  byId('map-export-mermaid').addEventListener('click', exportMermaid);
  byId('map-export-svg').addEventListener('click', exportSvg);
  byId('route-method-filter').addEventListener('change', (event) => {
    state.routesMethod = event.target.value;
    renderRoutes();
  });
  byId('route-path-filter').addEventListener('input', (event) => {
    state.routesPath = event.target.value;
    renderRoutes();
  });
  byId('configuration-search').addEventListener('input', (event) => {
    state.configurationQuery = event.target.value;
    renderConfigurations();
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

  if (window.ATLAS_INDEX) {
    initialize(window.ATLAS_INDEX);
  } else {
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
  }
})();
