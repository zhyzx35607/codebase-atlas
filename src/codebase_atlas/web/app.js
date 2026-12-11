(() => {
  const byId = (id) => document.getElementById(id);
  const state = { index: null, classNames: new Set(), databaseMap: { models: [], relationships: [] }, databaseQuery: '', databaseModel: null, query: '', symbol: null, module: null, route: null, routesMethod: '', routesPath: '', view: 'impact', history: { request: 0, commitRequest: 0, path: '', start: null, end: null, commits: [], selectedHash: null }, todos: { items: [], sources: {}, selected: null, directory: 'all', file: '', marker: 'all', keyword: '' }, filters: { package: 'all', fileType: 'all', kind: 'all', changed: false } };
  const SVG_NS = 'http://www.w3.org/2000/svg';

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const moduleById = (id) => state.index.modules.find((item) => item.id === id);
  const symbolsForModule = (moduleId) => state.index.symbols.filter((item) => item.module === moduleId);
  const symbolKind = (symbol) => {
    const parent = (symbol.qualname || symbol.name).slice(0, -(symbol.name.length + 1));
    return symbol.kind === 'function' && parent && state.classNames.has(`${symbol.module}:${parent}`)
      ? 'method'
      : symbol.kind;
  };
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
    byId('database-view').hidden = view !== 'database';
    byId('routes-view').hidden = view !== 'routes';
    byId('todos-view').hidden = view !== 'todos';
    byId('history-view').hidden = view !== 'history';
    if (view === 'map' && state.index) renderMap();
    if (view === 'database' && state.index) renderDatabaseMap();
    byId('view-hint').textContent = view === 'impact'
      ? 'Select a symbol to trace where it is used'
      : view === 'map' ? 'Filter packages and select a module to explore dependencies'
        : view === 'database' ? 'Search tables and follow declared model relationships'
          : view === 'routes' ? 'Select an endpoint to inspect its handler'
            : view === 'todos' ? '按目录、文件、标记和关键词筛选代码待办'
              : '查看提交记录、变更差异和代码行归属';
  }

  function historyDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? (value || '日期未知') : date.toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
  }

  function normalizedHistoryPath(path) {
    return String(path || '').replace(/\\/g, '/').replace(/^\.\//, '');
  }

  function historyPathMatches(actual, expected) {
    const left = normalizedHistoryPath(actual);
    const right = normalizedHistoryPath(expected);
    return Boolean(left && right && (left === right || left.endsWith(`/${right}`)));
  }

  function setHistoryEmpty(root, message) {
    root.replaceChildren(el('div', 'history-empty', message));
  }

  function renderHistoryCommits(commits) {
    const root = byId('history-commits');
    root.replaceChildren();
    byId('history-commit-count').textContent = String(commits.length);
    if (!commits.length) {
      setHistoryEmpty(root, '没有找到该文件的提交记录。');
      return;
    }
    for (const commit of commits) {
      const button = el('button', `history-commit${state.history.selectedHash === commit.hash ? ' active' : ''}`);
      button.type = 'button';
      button.setAttribute('aria-pressed', String(state.history.selectedHash === commit.hash));
      const top = el('span', 'history-commit-top');
      top.append(el('span', 'commit-hash', commit.short_hash || String(commit.hash || '').slice(0, 7)));
      top.append(el('span', 'commit-date', historyDate(commit.date)));
      button.append(top);
      button.append(el('span', 'history-commit-subject', commit.subject || '（无提交说明）'));
      button.append(el('span', 'history-commit-author', commit.author || '作者未知'));
      button.append(el('span', 'history-commit-files', commit.historyPath || state.history.path));
      button.addEventListener('click', () => showCommitDetail(commit));
      root.append(button);
    }
  }

  function renderHistoryBlame(lines, start, end, reason = '') {
    const root = byId('history-blame');
    const range = start == null ? '文件前 200 行' : `第 ${start}${end != null && end !== start ? `–${end}` : ''} 行`;
    byId('history-blame-range').textContent = range;
    root.replaceChildren();
    if (!lines.length) {
      setHistoryEmpty(root, reason ? `无法读取行归属：${reason}` : '没有可显示的行归属记录。');
      return;
    }
    for (const line of lines) {
      const row = el('div', 'blame-line');
      row.append(el('span', 'blame-number', String(line.line)));
      const copy = el('div', 'blame-copy');
      const meta = el('div', 'blame-meta');
      const commit = el('button', 'blame-commit', line.short_hash || String(line.hash || '').slice(0, 7));
      commit.type = 'button';
      commit.title = '查看此行对应的提交差异';
      commit.addEventListener('click', () => showCommitDetail({
        hash: line.hash,
        short_hash: line.short_hash,
        subject: `第 ${line.line} 行的来源`,
        author: line.author,
        date: line.date,
        historyPath: state.history.path,
      }));
      meta.append(commit);
      meta.append(el('span', 'blame-author', line.author || '作者未知'));
      meta.append(el('span', 'blame-date', historyDate(line.date)));
      copy.append(meta);
      copy.append(el('pre', 'blame-text', line.text || ' '));
      row.append(copy);
      root.append(row);
    }
  }

  async function showHistory(path, start = null, end = null, label = '') {
    const history = state.history;
    const request = ++history.request;
    history.commitRequest += 1;
    history.path = normalizedHistoryPath(path);
    history.start = start == null ? null : Number(start);
    history.end = end == null ? null : Number(end);
    history.commits = [];
    history.selectedHash = null;
    byId('history-context').textContent = `${label ? `${label} · ` : ''}${history.path}${history.start != null ? `:${history.start}${history.end != null && history.end !== history.start ? `–${history.end}` : ''}` : ''}`;
    byId('history-status').textContent = '正在读取 Git 历史…';
    byId('history-commit-count').textContent = '0';
    byId('history-blame-range').textContent = '';
    byId('commit-detail').hidden = true;
    byId('commit-detail').replaceChildren();
    setHistoryEmpty(byId('history-commits'), '正在读取提交记录…');
    setHistoryEmpty(byId('history-blame'), '正在读取行归属…');
    setView('history');
    if (!history.path) {
      byId('history-status').textContent = '当前项目没有可查询的文件路径。';
      setHistoryEmpty(byId('history-commits'), '无法查询空文件路径。');
      setHistoryEmpty(byId('history-blame'), '无法查询空文件路径。');
      return;
    }

    const query = new URLSearchParams({ path: history.path, limit: '20' });
    if (history.start != null && history.end != null) {
      query.set('start', String(history.start));
      query.set('end', String(history.end));
    }
    try {
      const response = await fetch(`/api/history?${query.toString()}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result = await response.json();
      if (request !== history.request) return;
      if (!result.available) {
        const reason = result.reason || 'Git 历史暂不可用。';
        byId('history-status').textContent = reason;
        setHistoryEmpty(byId('history-commits'), reason);
        renderHistoryBlame([], history.start, history.end, reason);
        return;
      }
      history.commits = Array.isArray(result.commits) ? result.commits : [];
      let pathAtCommit = history.path;
      for (const commit of history.commits) {
        commit.historyPath = pathAtCommit;
        const rename = (commit.renames || []).find((item) => historyPathMatches(item.to, pathAtCommit));
        if (rename) {
          commit.historyPreviousPath = rename.from;
          commit.historyNextPath = rename.to;
          pathAtCommit = rename.from;
        }
      }
      renderHistoryCommits(history.commits);
      renderHistoryBlame(Array.isArray(result.blame) ? result.blame : [], history.start, history.end, result.blame_reason || '');
      byId('history-status').textContent = history.commits.length
        ? `已找到 ${history.commits.length} 条提交记录；选择一条记录可查看说明和文件差异。`
        : 'Git 仓库中没有该文件的提交记录。';
    } catch (error) {
      if (request !== history.request) return;
      const message = `读取 Git 历史失败：${error.message}`;
      byId('history-status').textContent = message;
      setHistoryEmpty(byId('history-commits'), message);
      renderHistoryBlame([], history.start, history.end, message);
    }
  }

  async function showCommitDetail(historyCommit) {
    const history = state.history;
    const hash = historyCommit.hash;
    if (!hash) return;
    const request = ++history.commitRequest;
    history.selectedHash = hash;
    renderHistoryCommits(history.commits);
    const root = byId('commit-detail');
    root.hidden = false;
    root.replaceChildren(el('div', 'history-empty', '正在读取提交说明和差异…'));
    try {
      const response = await fetch(`/api/commit?hash=${encodeURIComponent(hash)}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result = await response.json();
      if (request !== history.commitRequest) return;
      if (!result.available || !result.commit) throw new Error(result.reason || '无法读取此提交。');
      const commit = result.commit;
      const candidates = [historyCommit.historyPath, historyCommit.historyPreviousPath, historyCommit.historyNextPath, history.path].filter(Boolean);
      const files = (commit.files || []).filter((file) => candidates.some((candidate) => historyPathMatches(file.path, candidate)));
      root.replaceChildren();
      const heading = el('div', 'commit-detail-heading');
      const copy = el('div', 'commit-detail-copy');
      copy.append(el('h3', '', commit.subject || historyCommit.subject || '（无提交说明）'));
      copy.append(el('p', '', `${commit.author || historyCommit.author || '作者未知'} · ${historyDate(commit.date || historyCommit.date)} · ${commit.short_hash || historyCommit.short_hash || String(hash).slice(0, 7)}`));
      heading.append(copy);
      root.append(heading);
      if (!files.length) {
        root.append(el('div', 'history-empty', '此提交未返回当前文件的变更差异。'));
        return;
      }
      for (const file of files) {
        const details = el('details', 'diff-file');
        details.open = files.length === 1;
        const summary = el('summary', 'diff-file-summary');
        summary.append(el('span', 'diff-file-path', file.path));
        summary.append(el('span', 'diff-file-meta', `+${file.additions || 0} / −${file.deletions || 0}`));
        details.append(summary);
        if (file.patch) {
          const patch = el('pre', 'diff-patch');
          for (const line of String(file.patch).replace(/\n$/, '').split('\n')) {
            const lineClass = line.startsWith('+') && !line.startsWith('+++') ? ' added'
              : line.startsWith('-') && !line.startsWith('---') ? ' removed' : '';
            patch.append(el('span', `diff-line${lineClass}`, line));
          }
          details.append(patch);
        } else {
          details.append(el('div', 'history-empty', `此文件没有可显示的文本差异（${file.status || '二进制或空差异'}）。`));
        }
        root.append(details);
      }
    } catch (error) {
      if (request !== history.commitRequest) return;
      root.replaceChildren(el('div', 'history-empty', `读取提交差异失败：${error.message}`));
    }
  }

  function resultRecords() {
    const firstSymbolByPath = new Map();
    for (const symbol of state.index.symbols) {
      const current = firstSymbolByPath.get(symbol.path);
      if (!current || symbol.lineno < current.lineno) firstSymbolByPath.set(symbol.path, symbol);
    }
    const symbols = state.index.symbols.map((symbol) => {
      return { type: 'symbol', kind: symbolKind(symbol), value: symbol };
    });
    const modules = state.index.modules.map((module) => {
      const firstSymbol = firstSymbolByPath.get(module.path);
      return { type: 'module', kind: 'module', line: firstSymbol?.lineno || 1, value: module };
    });
    return [...symbols, ...modules];
  }

  function fuzzyFieldScore(value, query) {
    const text = String(value || '').toLowerCase();
    const exactIndex = text.indexOf(query);
    if (exactIndex >= 0) return (exactIndex === 0 ? 0 : 4 + exactIndex) + (text.length - query.length) * 0.01;

    let position = -1;
    let gaps = 0;
    for (const character of query) {
      const next = text.indexOf(character, position + 1);
      if (next < 0) return Infinity;
      if (position >= 0) gaps += next - position - 1;
      position = next;
    }
    return 20 + gaps * 2 + (position - query.length + 1) * 0.1;
  }

  function kindLabel(kind) {
    return ({ class: '类', function: '函数', method: '方法', module: '文件', config: '配置', route: '路由' })[kind] || '符号';
  }

  function resultScore(record, query) {
    const item = record.value;
    const fields = record.type === 'symbol'
      ? [item.name, item.qualname, item.module, item.path, record.kind, kindLabel(record.kind)]
      : [item.name, item.id, item.path, 'file 文件'];
    return query.split(/\s+/).reduce((total, term) => {
      const score = Math.min(...fields.map((field, index) => fuzzyFieldScore(field, term) + index * 2));
      return Number.isFinite(score) ? total + score : Infinity;
    }, 0);
  }

  function renderResults() {
    const root = byId('search-results');
    const query = state.query.trim().toLowerCase();
    const changed = changedPaths();
    const routeHandlers = new Set(state.index.routes.map((route) => route.handler));
    const all = resultRecords().map((record) => ({ ...record, score: query ? resultScore(record, query) : 0 })).filter((record) => {
      const module = record.type === 'module' ? record.value : moduleById(record.value.module);
      const path = record.value.path || module?.path || '';
      if (state.filters.package !== 'all' && packageForModule(module) !== state.filters.package) return false;
      if (state.filters.fileType !== 'all' && fileType(path) !== state.filters.fileType) return false;
      if (state.filters.kind === 'module' && record.type !== 'module') return false;
      if (state.filters.kind === 'class' && record.kind !== 'class') return false;
      if (state.filters.kind === 'function' && record.kind !== 'function') return false;
      if (state.filters.kind === 'method' && record.kind !== 'method') return false;
      if (state.filters.kind === 'config' && record.kind !== 'config') return false;
      if (state.filters.kind === 'route' && (record.type !== 'symbol' || !routeHandlers.has(record.value.id))) return false;
      if (state.filters.changed && !(module?.changed || changed.has(path))) return false;
      return Number.isFinite(record.score);
    });
    all.sort((left, right) => {
      return left.score - right.score
        || left.value.name.localeCompare(right.value.name)
        || String(left.value.path).localeCompare(String(right.value.path));
    });
    const shown = all.slice(0, 300);
    byId('result-count').textContent = `${all.length}${all.length > 300 ? '+' : ''} 个结果`;
    root.replaceChildren();

    if (!shown.length) {
      root.append(el('div', 'no-results', query || state.filters.package !== 'all' || state.filters.changed || state.filters.kind !== 'all'
        ? '没有符合条件的函数、类、方法或文件。'
        : '当前索引中没有可搜索的代码符号。'));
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
      button.setAttribute('aria-label', `${kindLabel(record.kind)} ${item.name}，${item.path}:${record.type === 'module' ? record.line : item.lineno}`);
      const top = el('span', 'result-top');
      const kind = record.kind;
      const marker = record.type === 'module' ? 'M' : kind === 'class' ? 'C' : kind === 'config' ? '=' : 'ƒ';
      top.append(el('span', `kind-dot ${kind}`, marker));
      top.append(el('span', 'result-name', item.name));
      button.append(top);
      button.append(el('span', 'result-kind', kindLabel(record.kind)));
      button.append(el('span', 'result-path', `${item.path}:${record.type === 'module' ? record.line : item.lineno}`));
      button.addEventListener('click', () => {
        navigateToLocation(item.path, record.type === 'module' ? record.line : item.lineno, record.type === 'symbol' ? item : null);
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
    const kind = symbolKind(symbol);
    byId('symbol-kind').textContent = String(kind || 'symbol').toUpperCase();
    byId('symbol-kind').classList.toggle('class', kind === 'class');
    byId('symbol-kind').classList.toggle('config', kind === 'config');
    byId('symbol-name').textContent = symbol.name;
    byId('symbol-qualname').textContent = symbol.qualname || symbol.name;
    byId('symbol-location').textContent = symbolLocation(symbol);
    byId('source-lines').textContent = `L${symbol.lineno}–${symbol.end_lineno || symbol.lineno}`;
    const historyLink = el('button', 'history-link', '查看文件历史');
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

  function focusSourceLine(line, source = byId('source-code')) {
    source.querySelectorAll('.code-line').forEach((row) => row.classList.remove('reference-marked'));
    const row = source.querySelector(`[data-line="${Number(line)}"]`);
    if (row) {
      row.classList.add('reference-marked');
      row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      source.focus({ preventScroll: true });
    }
  }

  function visibleTodos() {
    const query = state.todos.keyword.trim().toLocaleLowerCase();
    const file = state.todos.file.trim().toLocaleLowerCase();
    return state.todos.items.filter((item) => {
      const path = normalizedHistoryPath(item.source_path || item.path);
      const directory = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '.';
      if (state.todos.directory !== 'all' && directory !== state.todos.directory && !directory.startsWith(`${state.todos.directory}/`)) return false;
      if (file && !path.toLocaleLowerCase().includes(file)) return false;
      if (state.todos.marker !== 'all' && item.marker !== state.todos.marker) return false;
      if (query && !`${path} ${item.text || ''} ${item.context || ''}`.toLocaleLowerCase().includes(query)) return false;
      return true;
    });
  }

  function renderTodoDetail(item) {
    const root = byId('todo-detail');
    root.replaceChildren();
    if (!item) {
      root.append(el('div', 'todo-empty', state.todos.items.length
        ? '当前筛选没有待办注释，请调整筛选条件。'
        : '此索引没有找到 TODO、FIXME 或 HACK 注释。'));
      return;
    }

    const path = normalizedHistoryPath(item.source_path || item.path);
    const lineNumber = Number(item.lineno) || 1;
    const heading = el('div', 'todo-detail-heading');
    const title = el('div', 'todo-detail-title');
    title.append(el('span', `todo-marker ${String(item.marker || '').toLowerCase()}`, item.marker || 'TODO'));
    title.append(el('h3', '', `${path}:${lineNumber}`));
    heading.append(title);
    const historyButton = el('button', 'history-link', '查看文件历史');
    historyButton.type = 'button';
    historyButton.addEventListener('click', () => showHistory(path, lineNumber, lineNumber, `${item.marker || 'TODO'} 注释`));
    heading.append(historyButton);
    root.append(heading);
    root.append(el('p', 'todo-comment', item.text || ''));
    root.append(el('div', 'todo-context-label', `源码上下文 · 第 ${lineNumber} 行已标记`));

    const sourceText = state.todos.sources[path]
      ?? state.todos.sources[`./${path}`]
      ?? item.context
      ?? '';
    const sourceLines = String(sourceText).replace(/\r\n/g, '\n').split('\n');
    const sourceStart = state.todos.sources[path] !== undefined || state.todos.sources[`./${path}`] !== undefined
      ? Math.max(1, lineNumber - 6)
      : Math.max(1, Number(item.context_start) || lineNumber);
    const sourceEnd = state.todos.sources[path] !== undefined || state.todos.sources[`./${path}`] !== undefined
      ? Math.min(sourceLines.length, lineNumber + 6)
      : sourceStart + sourceLines.length - 1;
    const code = el('div', 'source-code todo-source-code');
    code.tabIndex = 0;
    code.setAttribute('aria-label', `${path} 第 ${lineNumber} 行源码上下文`);
    for (let number = sourceStart; number <= sourceEnd; number += 1) {
      const row = el('div', `code-line${number === lineNumber ? ' reference-marked' : ''}`);
      row.dataset.line = String(number);
      row.id = `todo-source-line-${number}`;
      row.append(el('span', 'line-number', String(number)));
      row.append(el('span', 'code-text', sourceLines[number - sourceStart] || ' '));
      code.append(row);
    }
    root.append(code);
    requestAnimationFrame(() => code.querySelector(`[data-line="${lineNumber}"]`)?.scrollIntoView({ block: 'center' }));
  }

  function renderTodos() {
    const visible = visibleTodos();
    byId('todo-result-count').textContent = `${visible.length.toLocaleString()} 条待办`;
    byId('todo-export').disabled = visible.length === 0;
    const selected = visible.find((item) => item.key === state.todos.selected) || visible[0] || null;
    state.todos.selected = selected?.key || null;
    const root = byId('todo-list');
    root.replaceChildren();
    if (!visible.length) {
      root.append(el('div', 'todo-empty', state.todos.items.length ? '没有符合条件的待办。' : '索引中没有待办注释。'));
    }
    visible.forEach((item) => {
      const path = normalizedHistoryPath(item.source_path || item.path);
      const button = el('button', `todo-item${item.key === state.todos.selected ? ' active' : ''}`);
      button.type = 'button';
      button.setAttribute('aria-current', String(item.key === state.todos.selected));
      button.append(el('span', `todo-marker ${String(item.marker || '').toLowerCase()}`, item.marker || 'TODO'));
      button.append(el('span', 'todo-item-location', `${path}:${Number(item.lineno) || 1}`));
      button.append(el('span', 'todo-item-text', item.text || ''));
      button.addEventListener('click', () => {
        state.todos.selected = item.key;
        const hash = `#todo=${encodeURIComponent(JSON.stringify([path, Number(item.lineno) || 1, item.marker || 'TODO']))}`;
        window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${hash}`);
        renderTodos();
        setView('todos');
      });
      root.append(button);
    });
    renderTodoDetail(selected);
  }

  function exportTodosMarkdown() {
    const items = visibleTodos();
    if (!items.length) return;
    const lines = ['# 代码待办清单', '', `筛选结果：${items.length} 条`, ''];
    items.forEach((item) => {
      const path = normalizedHistoryPath(item.source_path || item.path);
      const lineNumber = Number(item.lineno) || 1;
      const source = state.todos.sources[path] ?? item.context ?? '';
      const sourceLines = String(source).replace(/\r\n/g, '\n').split('\n');
      const start = state.todos.sources[path] !== undefined ? Math.max(1, lineNumber - 6) : Math.max(1, Number(item.context_start) || lineNumber);
      const end = state.todos.sources[path] !== undefined ? Math.min(sourceLines.length, lineNumber + 6) : start + sourceLines.length - 1;
      const context = sourceLines.slice(start - 1, end).join('\n');
      lines.push(`- [ ] **${item.marker || 'TODO'}** ${item.text || ''} · [${path}:${lineNumber}](${path}#L${lineNumber})`);
      if (context) lines.push('', '```text', context, '```');
      lines.push('');
    });
    const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' }));
    const link = el('a');
    link.href = url;
    link.download = 'code-todos.md';
    link.click();
    URL.revokeObjectURL(url);
  }

  function openTodoHash() {
    if (!window.location.hash.startsWith('#todo=')) return;
    try {
      const [path, line, marker] = JSON.parse(decodeURIComponent(window.location.hash.slice(6)));
      const item = state.todos.items.find((candidate) => normalizedHistoryPath(candidate.source_path || candidate.path) === path
        && Number(candidate.lineno) === Number(line) && candidate.marker === marker);
      if (!item) return;
      state.todos.selected = item.key;
      setView('todos');
      renderTodos();
    } catch {
      // Ignore an unrelated or malformed page fragment.
    }
  }

  function navigateToLocation(path, line, preferredSymbol = null) {
    const module = moduleForPath(path);
    const symbols = state.index.symbols
      .filter((item) => item.path === path && item.lineno <= line && item.end_lineno >= line)
      .sort((left, right) => (right.end_lineno - right.lineno) - (left.end_lineno - left.lineno));
    const symbol = preferredSymbol || symbols[0]
      || state.index.symbols.filter((item) => item.path === path).sort((left, right) => left.lineno - right.lineno)[0];
    if (symbol) {
      selectSymbol(symbol);
      if (!(symbol.start_lineno <= line && symbol.end_lineno >= line) && module?.source) {
        renderSource({ source: module.source, lineno: 1 });
      }
      requestAnimationFrame(() => focusSourceLine(line));
      return;
    }
    if (module) {
      state.module = module.id;
      setView('map');
      renderMap();
      renderResults();
      requestAnimationFrame(() => focusSourceLine(line, byId('map-source-code')));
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

    const historyButton = el('button', 'history-link route-history-link', '查看文件历史');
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
      const row = el('tr', 'route-empty-row');
      const cell = el('td');
      cell.colSpan = 5;
      cell.append(el('div', 'route-empty', hasFilters ? 'No endpoints match these filters.' : 'No statically discoverable FastAPI or Flask endpoints were found.'));
      row.append(cell);
      root.append(row);
      renderRouteDetail(null);
      return;
    }

    for (const route of routes) {
      const row = el('tr', `route-item${state.route === route ? ' active' : ''}${route.resolved ? '' : ' unresolved'}`);
      const frameworkCell = el('td');
      frameworkCell.append(el('span', 'route-framework', route.framework || 'HTTP'));
      row.append(frameworkCell);

      const methodCell = el('td');
      const methods = el('span', 'route-methods-cell');
      for (const method of route.methods || []) methods.append(el('span', 'route-method', method));
      methodCell.append(methods);
      row.append(methodCell);

      const pathCell = el('td');
      const selectRoute = el('button', 'route-row-select', route.resolved ? (route.path || '/') : 'Unresolved route path');
      selectRoute.type = 'button';
      selectRoute.addEventListener('click', () => {
        state.route = route;
        renderRoutes();
      });
      pathCell.append(selectRoute);
      if (!route.resolved) pathCell.append(el('span', 'route-item-expression', route.path_expression || 'Dynamic path expression'));
      row.append(pathCell);

      const handlerCell = el('td');
      const handler = routeHandler(route);
      if (handler) {
        const openHandler = el('button', 'route-row-handler', route.handler_name || handler.name);
        openHandler.type = 'button';
        openHandler.title = `Open handler at ${handler.path}:${handler.lineno}`;
        openHandler.addEventListener('click', () => selectSymbol(handler));
        handlerCell.append(openHandler);
      } else {
        handlerCell.append(el('span', 'route-item-handler', route.handler_name || 'Unknown handler'));
      }
      row.append(handlerCell);

      const sourceCell = el('td');
      sourceCell.append(el('span', 'route-item-location', `${route.source_path || 'Unknown source'}:${route.lineno || 1}`));
      row.append(sourceCell);
      root.append(row);
    }
    renderRouteDetail(state.route);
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
    const historyButton = el('button', 'history-link module-history-link', '查看文件历史');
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

  function databaseRelations() {
    const relations = [...(state.databaseMap.relationships || [])];
    const seen = new Set(relations.map((relation) => [relation.from, relation.to, relation.kind, relation.name, relation.path, relation.lineno].join('|')));
    for (const model of state.databaseMap.models) {
      for (const relation of model.relationships || []) {
        const record = {
          ...relation,
          from: relation.from || model.id,
          path: relation.path || model.path,
          lineno: relation.lineno || model.lineno,
        };
        const key = [record.from, record.to, record.kind, record.name, record.path, record.lineno].join('|');
        if (!seen.has(key)) {
          relations.push(record);
          seen.add(key);
        }
      }
    }
    return relations;
  }

  function databaseModelSource(model) {
    navigateToLocation(model.path, model.lineno || 1);
  }

  function selectDatabaseModel(modelId) {
    state.databaseModel = modelId;
    renderDatabaseMap();
  }

  function renderDatabaseDetail(model, relations, modelById) {
    const root = byId('database-detail');
    root.replaceChildren();
    if (!model) {
      root.append(el('div', 'database-empty', state.databaseMap.models.length
        ? 'No database entities match this search.'
        : 'No statically recognized SQLAlchemy or Django models were found in this index.'));
      return;
    }

    const heading = el('div', 'database-detail-heading');
    const copy = el('div');
    copy.append(el('h3', '', model.name || model.table || 'Database model'));
    copy.append(el('p', '', `${model.framework || 'Database'} · ${model.table || 'table name not declared'} · ${model.path}:${model.lineno || 1}`));
    heading.append(copy);
    const source = el('button', 'database-source-link', `Open source · ${model.path}:${model.lineno || 1}`);
    source.type = 'button';
    source.addEventListener('click', () => databaseModelSource(model));
    heading.append(source);
    root.append(heading);

    const declared = relations.filter((relation) => relation.from === model.id);
    const section = el('div', 'database-relations');
    if (!declared.length) {
      section.append(el('div', 'database-empty', 'No explicit relationships were recognized for this model.'));
    }
    for (const relation of declared) {
      const target = relation.to ? modelById.get(relation.to) : null;
      const unresolved = relation.dynamic || !relation.resolved || !target;
      const item = el('div', `database-relation${unresolved ? ' unresolved' : ''}`);
      const label = relation.name || relation.kind || 'relationship';
      item.append(el('span', 'database-relation-name', `${label} → ${target?.name || relation.target || 'unknown target'}`));
      const status = relation.dynamic ? 'Dynamic target' : unresolved ? 'Unresolved target' : `${target.table || target.name} · ${relation.kind || 'relationship'}`;
      item.append(el('span', 'database-relation-meta', `${status} · ${relation.path || model.path}:${relation.lineno || model.lineno || 1}`));
      const actions = el('div', 'database-relation-actions');
      if (relation.path) {
        const declaration = el('button', 'database-source-link', 'Declaration');
        declaration.type = 'button';
        declaration.addEventListener('click', () => navigateToLocation(relation.path, relation.lineno || 1));
        actions.append(declaration);
      }
      if (target) {
        const targetButton = el('button', 'database-source-link', `Open ${target.name}`);
        targetButton.type = 'button';
        targetButton.addEventListener('click', () => databaseModelSource(target));
        actions.append(targetButton);
      }
      item.append(actions);
      section.append(item);
    }
    root.append(section);
  }

  function renderDatabaseMap() {
    const root = byId('database-map');
    const list = byId('database-entities');
    const models = state.databaseMap.models || [];
    const allRelations = databaseRelations();
    const modelById = new Map(models.map((model) => [model.id, model]));
    const query = state.databaseQuery.trim().toLowerCase();
    const visible = models.filter((model) => {
      if (!query) return true;
      const fields = (model.columns || []).map((column) => `${column.name} ${column.type || ''} ${column.foreign_key || ''}`).join(' ');
      const relationText = (model.relationships || []).map((relation) => `${relation.name || ''} ${relation.target || ''}`).join(' ');
      return `${model.name} ${model.table} ${model.framework} ${model.path} ${fields} ${relationText}`.toLowerCase().includes(query);
    }).sort((left, right) => String(left.table || left.name).localeCompare(String(right.table || right.name)) || String(left.path).localeCompare(String(right.path)));
    const visibleIds = new Set(visible.map((model) => model.id));
    const edges = allRelations.filter((relation) => relation.resolved && !relation.dynamic && relation.from && relation.to && visibleIds.has(relation.from) && visibleIds.has(relation.to));
    if (!visibleIds.has(state.databaseModel)) state.databaseModel = visible[0]?.id || null;

    list.replaceChildren();
    for (const model of visible) {
      const button = el('button', `database-entity${model.id === state.databaseModel ? ' active' : ''}`);
      button.type = 'button';
      button.setAttribute('aria-current', String(model.id === state.databaseModel));
      button.append(el('span', 'database-entity-name', model.name || model.table));
      button.append(el('span', 'database-entity-meta', `${model.framework || 'Database'} · ${model.table || 'table not declared'}`));
      button.append(el('span', 'database-entity-location', `${model.path}:${model.lineno || 1}`));
      button.addEventListener('click', () => selectDatabaseModel(model.id));
      list.append(button);
    }
    if (!visible.length) {
      list.append(el('div', 'database-empty', models.length ? 'No entities match this search.' : 'No database models found.'));
    }

    root.replaceChildren();
    if (!visible.length) {
      root.style.minWidth = '100%';
      root.style.minHeight = '300px';
      renderDatabaseDetail(null, allRelations, modelById);
      byId('database-summary').textContent = models.length
        ? 'No database entities match this search.'
        : 'No statically recognized SQLAlchemy or Django models are available in this index.';
      return;
    }

    const nodeWidth = 300;
    const positions = new Map();
    const rows = [];
    let rowY = 18;
    for (let index = 0; index < visible.length; index += 2) {
      const row = visible.slice(index, index + 2).map((model, column) => {
        const modelRelations = allRelations.filter((relation) => relation.from === model.id);
        const uncertain = modelRelations.filter((relation) => relation.dynamic || !relation.resolved || !relation.to);
        const height = 49 + Math.max(1, (model.columns || []).length) * 18 + uncertain.length * 16 + 8;
        const node = { model, x: 18 + column * 350, y: rowY, width: nodeWidth, height, uncertain };
        positions.set(model.id, node);
        return node;
      });
      rows.push(row);
      rowY += Math.max(...row.map((node) => node.height)) + 32;
    }

    const width = Math.max(640, nodeWidth * 2 + 88);
    const height = Math.max(300, rowY);
    const svg = svgElement('svg', { xmlns: SVG_NS, width, height, viewBox: `0 0 ${width} ${height}`, 'aria-label': 'Database tables and relationships' });
    const defs = svgElement('defs');
    const marker = svgElement('marker', { id: 'database-arrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto' });
    marker.append(svgElement('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: 'context-stroke' }));
    defs.append(marker);
    svg.append(defs);

    const selected = positions.get(state.databaseModel);
    const relatedIds = new Set([state.databaseModel]);
    for (const edge of edges) {
      if (edge.from === state.databaseModel) relatedIds.add(edge.to);
      if (edge.to === state.databaseModel) relatedIds.add(edge.from);
    }
    for (const edge of edges) {
      const start = positions.get(edge.from);
      const end = positions.get(edge.to);
      if (!start || !end) continue;
      const sameColumn = start.x === end.x;
      const forward = start.x < end.x;
      const sx = sameColumn ? start.x + nodeWidth : start.x + (forward ? nodeWidth : 0);
      const ex = sameColumn ? end.x + nodeWidth : end.x + (forward ? 0 : nodeWidth);
      const sy = start.y + 30;
      const ey = end.y + 30;
      const bend = sameColumn ? sx + 30 : (sx + ex) / 2;
      const path = svgElement('path', {
        d: `M ${sx} ${sy} C ${bend} ${sy}, ${bend} ${ey}, ${ex} ${ey}`,
        class: `database-edge${selected && relatedIds.has(edge.from) && relatedIds.has(edge.to) ? ' related' : selected ? ' dimmed' : ''}`,
        'marker-end': 'url(#database-arrow)',
        'data-source': edge.from,
        'data-target': edge.to,
        tabindex: '0',
        role: 'button',
        'aria-label': `${modelById.get(edge.from)?.name || edge.from} relates to ${modelById.get(edge.to)?.name || edge.to}`,
      });
      const title = svgElement('title');
      title.textContent = `${edge.name || edge.kind || 'relationship'} · ${modelById.get(edge.from)?.table || edge.from} → ${modelById.get(edge.to)?.table || edge.to} · ${edge.path || ''}:${edge.lineno || 1}`;
      path.append(title);
      path.addEventListener('click', () => {
        if (edge.path) navigateToLocation(edge.path, edge.lineno || 1);
        else selectDatabaseModel(edge.from);
      });
      path.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          if (edge.path) navigateToLocation(edge.path, edge.lineno || 1);
          else selectDatabaseModel(edge.from);
        }
      });
      svg.append(path);
    }

    for (const row of rows) {
      for (const node of row) {
        const { model, x, y, height: nodeHeight, uncertain } = node;
        const modelRelations = allRelations.filter((relation) => relation.from === model.id);
        const dimmed = selected && !relatedIds.has(model.id);
        const group = svgElement('g', {
          class: `database-node${model.id === state.databaseModel ? ' selected' : ''}${dimmed ? ' dimmed' : ''}`,
          transform: `translate(${x},${y})`,
          tabindex: '0',
          role: 'button',
          'aria-label': `Select ${model.table || model.name}`,
          'data-model': model.id,
        });
        group.append(svgElement('rect', { width: nodeWidth, height: nodeHeight, rx: 7 }));
        const name = svgElement('text', { class: 'database-node-title', x: 10, y: 17 });
        name.textContent = String(model.name || model.table || 'Model').slice(0, 38);
        group.append(name);
        const table = svgElement('text', { class: 'database-node-meta', x: 10, y: 33 });
        table.textContent = `${model.table || 'table not declared'} · ${model.framework || 'Database'}`.slice(0, 54);
        group.append(table);

        let lineY = 52;
        const columns = model.columns || [];
        if (!columns.length) {
          const noColumns = svgElement('text', { class: 'database-column-meta', x: 10, y: lineY + 4 });
          noColumns.textContent = 'No columns recognized';
          group.append(noColumns);
          lineY += 18;
        }
        for (const column of columns) {
          const columnName = svgElement('text', { class: `database-column-name${column.primary_key ? ' key' : ''}`, x: 10, y: lineY + 4 });
          columnName.textContent = String(column.name || 'field').slice(0, 30);
          columnName.style.pointerEvents = 'auto';
          columnName.style.cursor = 'pointer';
          columnName.setAttribute('tabindex', '0');
          columnName.setAttribute('role', 'button');
          columnName.setAttribute('aria-label', `Open ${column.name || 'field'} source at ${column.path || model.path}:${column.lineno || model.lineno || 1}`);
          const openColumnSource = (event) => {
            event.stopPropagation();
            navigateToLocation(column.path || model.path, column.lineno || model.lineno || 1);
          };
          columnName.addEventListener('click', openColumnSource);
          columnName.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              openColumnSource(event);
            }
          });
          const columnType = svgElement('text', { class: 'database-column-meta', x: 186, y: lineY + 4 });
          columnType.textContent = String(column.type || '').slice(0, 13);
          const tags = [column.primary_key ? 'PK' : '', column.foreign_key ? 'FK' : '', column.nullable === false ? 'required' : column.nullable === true ? 'nullable' : ''].filter(Boolean).join(' · ');
          const columnTags = svgElement('text', { class: `database-column-meta${column.primary_key || column.foreign_key ? ' key' : ''}`, x: 10, y: lineY + 14 });
          columnTags.textContent = tags;
          group.append(columnName, columnType, columnTags);
          lineY += 18;
        }
        if (uncertain.length) {
          for (const relation of uncertain) {
            const target = relation.target || 'unknown target';
            const label = relation.dynamic ? 'Dynamic' : 'Unresolved';
            const text = svgElement('text', { class: 'database-unresolved', x: 10, y: lineY + 4 });
            text.textContent = `${label} ${relation.name || relation.kind || 'relationship'} → ${target}`.slice(0, 50);
            group.append(text);
            lineY += 16;
          }
        }
        const activate = () => selectDatabaseModel(model.id);
        group.addEventListener('click', activate);
        group.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            activate();
          }
        });
        svg.append(group);
      }
    }

    root.style.minWidth = `${width}px`;
    root.style.minHeight = `${height}px`;
    root.append(svg);
    const selectedModel = modelById.get(state.databaseModel);
    renderDatabaseDetail(selectedModel, allRelations, modelById);
    const unresolvedCount = allRelations.filter((relation) => relation.dynamic || !relation.resolved).length;
    byId('database-summary').textContent = `${models.length} entities · ${allRelations.length} declared relationships · ${unresolvedCount} unresolved or dynamic`;
  }

  function fillFilter(select, values, allLabel, labels = {}) {
    select.replaceChildren(new Option(allLabel, 'all'));
    values.forEach((value) => select.add(new Option(labels[value] || value, value)));
  }

  function initialize(index) {
    state.databaseMap = {
      models: Array.isArray(index.database_map?.models) ? index.database_map.models : [],
      relationships: Array.isArray(index.database_map?.relationships) ? index.database_map.relationships : [],
    };
    state.index = {
      ...index,
      modules: Array.isArray(index.modules) ? index.modules : [],
      symbols: Array.isArray(index.symbols) ? index.symbols : [],
      references: Array.isArray(index.references) ? index.references : [],
      routes: Array.isArray(index.routes) ? index.routes : [],
      changed_files: Array.isArray(index.changed_files) ? index.changed_files : [],
    };
    const todoReport = index.todos || {};
    state.todos.sources = Object.fromEntries(Object.entries(todoReport.sources || {})
      .map(([path, source]) => [normalizedHistoryPath(path), source]));
    state.todos.items = (Array.isArray(todoReport.items) ? todoReport.items : []).map((item, position) => ({
      ...item,
      source_path: normalizedHistoryPath(item.source_path || item.path),
      key: `${normalizedHistoryPath(item.source_path || item.path)}:${item.lineno}:${item.marker}:${position}`,
    }));
    state.classNames = new Set(state.index.symbols
      .filter((symbol) => symbol.kind === 'class')
      .map((symbol) => `${symbol.module}:${symbol.qualname || symbol.name}`));
    fillFilter(byId('package-filter'), [...new Set(state.index.modules.map(packageForModule))].sort(), '全部包');
    fillFilter(byId('file-type-filter'), [...new Set(state.index.modules.map((module) => fileType(module.path)))].sort(), '全部文件类型');
    fillFilter(byId('kind-filter'), ['class', 'function', 'method', 'config', 'route', 'module'], '全部类型', {
      class: '类', function: '函数', method: '方法', config: '配置', route: '路由', module: '文件',
    });
    const directories = new Set();
    state.todos.items.forEach((item) => {
      const parts = item.source_path.split('/');
      if (parts.length === 1) directories.add('.');
      else for (let depth = 1; depth < parts.length; depth += 1) directories.add(parts.slice(0, depth).join('/'));
    });
    fillFilter(byId('todo-directory-filter'), [...directories].sort(), '全部目录', { '.': '根目录' });
    fillFilter(byId('todo-marker-filter'), [...new Set(state.todos.items.map((item) => item.marker).filter(Boolean))].sort(), '全部标记');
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
    renderResults();
    renderMap();
    renderDatabaseMap();
    renderRouteFilters();
    renderRoutes();
    renderTodos();
    openTodoHash();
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
  byId('map-package').addEventListener('change', (event) => {
    state.package = event.target.value;
    if (!visibleGraph().nodes.some((node) => node.id === state.module)) state.module = null;
    renderMap();
  });
  byId('map-export-mermaid').addEventListener('click', exportMermaid);
  byId('map-export-svg').addEventListener('click', exportSvg);
  byId('database-search').addEventListener('input', (event) => {
    state.databaseQuery = event.target.value;
    renderDatabaseMap();
  });
  byId('route-method-filter').addEventListener('change', (event) => {
    state.routesMethod = event.target.value;
    renderRoutes();
  });
  byId('route-path-filter').addEventListener('input', (event) => {
    state.routesPath = event.target.value;
    renderRoutes();
  });
  byId('todo-directory-filter').addEventListener('change', (event) => {
    state.todos.directory = event.target.value;
    renderTodos();
  });
  byId('todo-file-filter').addEventListener('input', (event) => {
    state.todos.file = event.target.value;
    renderTodos();
  });
  byId('todo-marker-filter').addEventListener('change', (event) => {
    state.todos.marker = event.target.value;
    renderTodos();
  });
  byId('todo-keyword-filter').addEventListener('input', (event) => {
    state.todos.keyword = event.target.value;
    renderTodos();
  });
  byId('todo-export').addEventListener('click', exportTodosMarkdown);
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

  fetch('./database_map.json', { cache: 'no-store' })
    .then((response) => response.ok ? response.json() : null)
    .then((databaseMap) => {
      if (!databaseMap) return;
      state.databaseMap = {
        models: Array.isArray(databaseMap.models) ? databaseMap.models : [],
        relationships: Array.isArray(databaseMap.relationships) ? databaseMap.relationships : [],
      };
      if (state.index) renderDatabaseMap();
    })
    .catch(() => {});
})();
