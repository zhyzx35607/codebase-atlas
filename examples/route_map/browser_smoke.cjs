// Run with an externally installed Playwright; no project npm dependencies needed.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

const repository = path.resolve(__dirname, '../..');
const report = path.resolve(process.argv[2] || '.tmp/api-route-map-round2/routes.html');
const evidence = path.resolve(process.argv[3] || path.join(__dirname, 'evidence/round2'));

async function main() {
  await fs.mkdir(evidence, { recursive: true });
  const browser = await chromium.launch({
    ...(process.env.BROWSER_EXECUTABLE_PATH
      ? { executablePath: process.env.BROWSER_EXECUTABLE_PATH } : {}),
  });
  const errors = { page: [], console: [], externalRequests: [] };
  const checks = [];
  try {
    const context = await browser.newContext({ offline: true, viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    page.on('pageerror', error => errors.page.push(error.message));
    page.on('console', message => {
      if (message.type() === 'error') errors.console.push(message.text());
    });
    page.on('request', request => {
      if (/^https?:/i.test(request.url())) errors.externalRequests.push(request.url());
    });
    await page.goto(pathToFileURL(report).href);
    assert.ok(page.url().startsWith('file://'));
    assert.equal(await page.locator('[data-route-row]').count(), 5);
    checks.push({ check: 'offline file page', routes: 5 });

    const search = page.locator('#route-search');
    const method = page.locator('#method-filter');
    const visibleHandlers = () => page.locator('[data-route-row]:visible td:nth-child(3)').allTextContents();
    const screenshot = name => page.screenshot({ path: path.join(evidence, name), animations: 'disabled' });

    await search.fill('/shop/orders');
    assert.deepEqual((await visibleHandlers()).sort(), ['read_order', 'save_order']);
    assert.equal(await page.locator('#route-count').textContent(), '显示 2 / 5 条接口');
    checks.push({ check: 'path search', query: '/shop/orders', handlers: ['read_order', 'save_order'] });
    await screenshot('path-search.png');

    await search.fill('POST');
    assert.deepEqual(await visibleHandlers(), ['save_order']);
    checks.push({ check: 'method text search', query: 'POST', handlers: ['save_order'] });
    await search.fill('/shop/orders');
    await method.selectOption('POST');
    assert.deepEqual(await visibleHandlers(), ['save_order']);
    checks.push({ check: 'path and method filter', query: '/shop/orders', method: 'POST', handlers: ['save_order'] });
    await screenshot('method-filter.png');

    await search.fill('/does-not-exist');
    assert.deepEqual(await visibleHandlers(), []);
    assert.equal(await page.locator('#route-count').textContent(), '显示 0 / 5 条接口');
    checks.push({ check: 'no matches', visibleRoutes: 0 });

    await method.selectOption('');
    await search.fill('read_order');
    const link = page.locator('[data-route-row]:visible [data-source-link]');
    assert.equal(await link.textContent(), 'routers/orders.py:7');
    const anchor = (await link.getAttribute('href')).slice(1);
    await link.click();
    await page.waitForFunction(id => {
      const target = document.getElementById(id);
      const box = target.getBoundingClientRect();
      return target.closest('details').open && target.matches(':target')
        && box.top >= 0 && box.bottom <= innerHeight;
    }, anchor);
    const target = page.locator(`#${anchor}`);
    const actualLine = await target.locator('.line-text').textContent();
    const sourcePath = 'examples/route_map/route_demo/routers/orders.py';
    const source = await fs.readFile(path.join(repository, sourcePath), 'utf8');
    assert.equal(actualLine, source.split('\n')[6]);
    assert.equal(actualLine.trim(), 'def read_order(order_id: int):');
    assert.notEqual(await target.evaluate(node => getComputedStyle(node).boxShadow), 'none');
    checks.push({ check: 'source navigation', source: sourcePath, line: 7, text: actualLine,
      expanded: true, highlighted: true, inViewport: true });
    await screenshot('source-line.png');

    await search.fill('');
    await page.setViewportSize({ width: 390, height: 844 });
    const dimensions = await page.evaluate(() => ({
      viewport: innerWidth, document: document.documentElement.scrollWidth,
    }));
    assert.ok(dimensions.document <= dimensions.viewport, JSON.stringify(dimensions));
    assert.deepEqual(errors, { page: [], console: [], externalRequests: [] });
    checks.push({ check: 'mobile document width', ...dimensions });
    const result = { browser: await browser.version(), protocol: 'file:', offline: true, checks, errors,
      screenshots: ['path-search.png', 'method-filter.png', 'source-line.png'] };
    await fs.writeFile(path.join(evidence, 'browser-checks.json'), JSON.stringify(result, null, 2) + '\n');
    console.log(JSON.stringify(result, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
