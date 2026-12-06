/* Loopback-only browser verification. Uses the repo's existing promo Playwright install. */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const net = require('node:net');
const { spawn } = require('node:child_process');

let playwright;
try { playwright = require(path.resolve(__dirname, '../../promo/node_modules/playwright')); }
catch (_) { console.log('SKIP: existing promo/node_modules/playwright is unavailable.'); process.exit(0); }

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const clean = (s, token) => String(s).split(token || '\0').join('<token>');
const freePort = () => new Promise((resolve, reject) => {
  const server = net.createServer(); server.listen(0, '127.0.0.1', () => {
    const port = server.address().port; server.close(() => resolve(port));
  }); server.on('error', reject);
});
const executable = process.env.LAKE_BROWSER_EXECUTABLE;
const channel = process.env.LAKE_BROWSER_CHANNEL || (process.platform === 'win32' ? 'chrome' : 'chromium');
const launch = { headless: true };
if (executable) launch.executablePath = executable;
else launch.channel = channel;

async function main() {
  let browser;
  try { browser = await playwright.chromium.launch(launch); }
  catch (_) {
    console.log(`SKIP: no installed ${channel} browser is launchable; set LAKE_BROWSER_EXECUTABLE to an installed browser.`);
    process.exitCode = 0; return;
  }
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'lake-browser-security-'));
  const screenshots = process.env.LAKE_SCREENSHOT_DIR ? path.resolve(process.env.LAKE_SCREENSHOT_DIR) : path.join(temp, 'screenshots');
  fs.mkdirSync(screenshots, { recursive: true });
  const port = await freePort();
  const root = temp.replaceAll('\\', '/');
  fs.writeFileSync(path.join(temp, 'config.toml'), `[lake]\ndata_dir = "${root}"\nport = ${port}\nsession_auth = true\nollama_url = "http://127.0.0.1:11434"\n`);
  const server = spawn(process.env.PYTHON || 'python', ['-u', '-B', path.join(__dirname, 'security_server.py'), temp, String(port)], {
    cwd: path.resolve(__dirname, '../..'), env: { ...process.env, PYTHONPATH: path.resolve(__dirname, '../..') },
    stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true,
  });
  let stdout = '', stderr = '', token = '', launchUrl = '';
  server.stdout.on('data', b => {
    stdout += b.toString();
    for (const line of b.toString().split(/\r?\n/))
      if (line && !line.startsWith('Lake is ready at ')) console.log(`[fixture] ${line}`);
  });
  server.stderr.on('data', b => { stderr += b.toString(); console.error(`[fixture stderr] ${b.toString().replace(/\r?\n$/, '')}`); });
  const base = `http://127.0.0.1:${port}`;
  const until = Date.now() + 180000;
  while (Date.now() < until && !launchUrl) {
    const match = stdout.match(/Lake is ready at (http:\/\/127\.0\.0\.1:\d+\/\?lake_token=([^\s]+))/);
    if (match) { launchUrl = match[1]; token = match[2]; break; }
    if (server.exitCode !== null) throw new Error(`fixture server exited (${server.exitCode}): ${clean(stderr, token)}`);
    await sleep(100);
  }
  if (!launchUrl) { server.kill(); await browser.close(); throw new Error(`fixture server startup timed out: ${clean(stdout + stderr, token)}`); }
  const fixture = JSON.parse(fs.readFileSync(path.join(temp, 'fixture-manifest.json'), 'utf8'));

  const failures = [], violations = [], blocked = [], errors = [];
  const context = await browser.newContext();
  let delayNextImport = false;
  await context.route('**/api/import', async route => {
    if (delayNextImport) { delayNextImport = false; await sleep(700); }
    await route.continue();
  });
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (!['127.0.0.1', 'localhost'].includes(url.hostname) && !['data:', 'blob:'].includes(url.protocol)) {
      blocked.push(url.origin); return route.abort();
    }
    return route.continue();
  });
  const page = await context.newPage();
  page.on('console', msg => { if (msg.type() === 'error') errors.push(clean(msg.text(), token)); });
  page.on('pageerror', e => errors.push(clean(e.message, token)));
  page.on('requestfailed', req => failures.push(`${req.method()} ${req.url()} ${req.failure()?.errorText}`));
  page.on('console', msg => { if (/Content Security Policy|Refused to/.test(msg.text())) violations.push(clean(msg.text(), token)); });
  await page.addInitScript(() => addEventListener('securitypolicyviolation', e => {
    (window.__cspViolations ||= []).push(`${e.violatedDirective}: ${e.blockedURI}`);
  }));
  await page.addInitScript(() => sessionStorage.setItem('lake-welcome-started', '1'));
  const report = [];
  const openIssues = [];
  const check = (name, ok, detail = '') => { report.push({ name, ok: !!ok, detail }); if (!ok) throw new Error(`${name}: ${detail || 'assertion failed'}`); };

  try {
    const response = await page.goto(launchUrl, { waitUntil: 'networkidle' });
    check('session exchange redirects to token-free URL', response.status() === 303 || new URL(page.url()).searchParams.get('lake_token') === null, new URL(page.url()).pathname + new URL(page.url()).search);
    check('bootstrap token absent after exchange', !page.url().includes(token), 'final URL must not contain launch token');
    await page.waitForSelector('#search:visible');
    const mainResponse = await page.request.get(base + '/');
    const csp = mainResponse.headers()['content-security-policy'] || '';
    check('strict CSP response header', csp.includes("script-src 'self'") && csp.includes("style-src 'self'"), csp);
    for (const url of ['/api/search?q=xssmarker', '/static/app.js']) {
      const r = await page.request.get(base + url); check(`security headers on ${url}`, !!r.headers()['x-content-type-options'] && !!r.headers()['referrer-policy'], String(r.status()));
    }
    const badHost = await page.request.get(base + '/', { headers: { Host: 'foreign.invalid' } });
    check('foreign Host rejected', badHost.status() === 403, String(badHost.status()));
    const badOrigin = await page.request.post(base + '/api/project', { headers: { Origin: 'https://foreign.invalid' }, data: { name: 'forbidden' } });
    check('foreign Origin rejected', badOrigin.status() === 403, String(badOrigin.status()));

    await page.goto(base + '/', { waitUntil: 'networkidle' });
    await page.locator('#search').fill('xssmarker');
    await page.waitForSelector(`.tile[data-id="${fixture.chatId}"]`);
    await page.screenshot({ path: path.join(screenshots, 'home-search.png'), fullPage: true });
    check('malicious search text stays inert', await page.evaluate(() => !window.__xss && !document.querySelector('#results script, #results img[onerror], #results svg[onload], #results a[href^="javascript:"]')));
    await page.locator(`.tile[data-id="${fixture.chatId}"]`).click();
    await page.waitForSelector('#reader:not([hidden])');
    check('transcript malicious text stays inert', await page.evaluate(() => !window.__xss && !document.querySelector('#chat script, #chat img[onerror], #chat svg[onload], #chat iframe[srcdoc], #chat a[href^="javascript:"]')));
    await page.screenshot({ path: path.join(screenshots, 'transcript.png'), fullPage: true });

    await page.locator('#back').click();
    await page.waitForFunction(() => !document.querySelector('#home-view').hidden);
    await page.locator('#palette-open').click();
    const categories = ['all', 'actions', 'chats', 'projects', 'tags'];
    for (const category of categories) {
      await page.locator(`.chip[data-category="${category}"]`).click();
      check(`palette ${category} category`, await page.locator('#palette-dialog').evaluate(d => d.open));
    }
    await page.locator('.chip[data-category="projects"]').click();
    await page.locator('#palette-query').fill('hostile project');
    check('hostile project palette value is text', await page.locator('#palette-results').innerText().then(t => t.toLowerCase().includes('hostile project')) && !(await page.locator('#palette-results img, #palette-results svg').count()));
    await page.locator('.chip[data-category="tags"]').click();
    await page.locator('#palette-query').fill('tag');
    check('hostile tag palette value is text', await page.locator('#palette-results').innerText().then(t => t.toLowerCase().includes('tag')) && !(await page.locator('#palette-results img, #palette-results svg').count()));
    await page.locator('#palette-query').fill('no-such-synthetic-match');
    check('palette no-match state', await page.locator('.palette-empty').count() === 1);
    check('palette hostile title is inert', await page.evaluate(() => !window.__xss && !document.querySelector('#palette-results img, #palette-results svg')));
    await page.screenshot({ path: path.join(screenshots, 'palette.png'), fullPage: true });
    await page.keyboard.press('Escape');
    const escapeClosed = !(await page.locator('#palette-dialog').evaluate(d => d.open));
    if (!escapeClosed) {
      openIssues.push('Escape did not close the command palette in Chrome; clicking its backdrop does.');
      await page.locator('#palette-dialog').click({ position: { x: 4, y: 4 } });
    }
    check('palette closes after dismissal', !(await page.locator('#palette-dialog').evaluate(d => d.open)));

    await page.locator('#duplicates-open').click(); await page.waitForSelector('#duplicates-dialog[open]');
    check('duplicates hostile title is inert', await page.evaluate(() => !window.__xss && !document.querySelector('#duplicates-list img[onerror], #duplicates-list svg[onload]')));
    await page.screenshot({ path: path.join(screenshots, 'duplicates.png'), fullPage: true });
    await page.keyboard.press('Escape');
    if (await page.locator('#duplicates-dialog').evaluate(d => d.open)) await page.locator('#duplicates-dialog').evaluate(d => d.close());

    await page.locator('#import-open').click();
    await page.locator('#paste').fill('User: Synthetic browser import marker browserimportmarker\nAssistant: A synthetic imported answer.');
    delayNextImport = true;
    await page.locator('#do-import').click();
    await page.waitForFunction(() => document.querySelector('#do-import').getAttribute('aria-busy') === 'true');
    check('import busy state appears', await page.locator('#do-import').getAttribute('aria-busy') === 'true');
    await page.waitForFunction(() => /Added \d+, updated \d+, skipped \d+, failed 0/.test(document.querySelector('#import-report').textContent), null, { timeout: 15000 });
    check('synthetic import report completes', await page.locator('#import-report').innerText().then(t => /Added 1, updated 0, skipped 0, failed 0/.test(t)));
    await page.screenshot({ path: path.join(screenshots, 'import-report.png'), fullPage: true });
    await page.locator('#import-dialog').evaluate(d => d.close());
    const hostileProjectValue = await page.locator('#project option').evaluateAll(options => options.find(o => o.textContent.toLowerCase().includes('hostile project'))?.value);
    check('hostile project filter option exists', !!hostileProjectValue);
    await page.locator('#project').selectOption(hostileProjectValue);
    await page.waitForTimeout(200);
    check('hostile project filter renders inertly', await page.evaluate(() => !window.__xss && !document.querySelector('select img, select svg')));
    const filterData = await page.evaluate(() => fetch('/api/filters').then(r => r.json()));
    check('hostile tag is returned as inert filter data', filterData.tags.includes(fixture.tag));

    await page.goto(base + '/design-system', { waitUntil: 'networkidle' });
    check('design system and loaders render', await page.locator('#design-view').isVisible() && await page.locator('lake-loader').count() >= 2);
    check('design SVG dimensions use attributes', await page.locator('#design-view svg[width][height]').count() >= 4);
    await page.screenshot({ path: path.join(screenshots, 'design-system.png'), fullPage: true });

    await page.goto(base + '/welcome', { waitUntil: 'networkidle' });
    await page.waitForSelector('#welcome-view:not([hidden])');
    await page.screenshot({ path: path.join(screenshots, 'welcome.png'), fullPage: true });
    check('welcome hostile content remains inert', await page.evaluate(() => !window.__xss && !document.querySelector('#welcome-view img[onerror], #welcome-view svg[onload], #welcome-view script')));
    const welcomeTile = page.locator(`.welcome-card[data-chat-id="${fixture.chatId}"]`);
    await welcomeTile.waitFor({ state: 'visible' });
    check('welcome tile carries deterministic hue', !!(await welcomeTile.getAttribute('data-hue')));
    await welcomeTile.click();
    await page.waitForFunction(() => !document.querySelector('#reader').hidden, null, { timeout: 10000 });
    await page.waitForFunction(() => document.querySelector('#chat').innerText.includes('xssmarker'), null, { timeout: 10000 });
    check('welcome tile transition opens its chat', await page.locator('#chat').innerText().then(t => t.includes('xssmarker')));
    await page.goto(base + '/welcome', { waitUntil: 'networkidle' });
    await page.waitForSelector('#welcome-start');
    const start = page.getByRole('button', { name: /Start/i });
    check('welcome Start action exists', await start.count() > 0);
    await start.first().click();
    await page.waitForTimeout(500);
    check('welcome start transition completes', await page.locator('#home-view').isVisible());
    const tile = page.locator(`.welcome-card[data-chat-id="${fixture.chatId}"]`);
    if (await tile.count()) { await tile.click(); await page.waitForTimeout(400); check('welcome tile transition completes', await page.locator('#reader').isVisible()); }

    const cspResults = await page.evaluate(() => window.__cspViolations || []);
    violations.push(...cspResults);
    check('no CSP violations', violations.length === 0, violations.join(' | '));
    check('no external request attempt', blocked.length === 0, blocked.join(', '));
    check('no failed requests or browser errors', failures.length === 0 && errors.length === 0, [...failures, ...errors].join(' | '));
    console.log(JSON.stringify({ result: 'PASS', browser: await browser.version(), checks: report, openIssues, screenshots, artifacts: process.argv.includes('--keep-artifacts') ? temp : '<temporary; removed>' }, null, 2));
    if (!process.argv.includes('--keep-artifacts')) {
      try { fs.rmSync(temp, { recursive: true, force: true }); }
      catch (_) { console.warn('Temporary fixture cleanup was denied by the host; the OS temp cleaner can remove it later.'); }
    }
  } catch (error) {
    console.error(JSON.stringify({ result: 'FAIL', error: clean(error.stack || error, token), browser: await browser.version(), checks: report, cspViolations: violations, failedRequests: failures, browserErrors: errors, blockedExternal: blocked, screenshots, artifacts: process.argv.includes('--keep-artifacts') ? temp : '<temporary; removed>' }, null, 2));
    if (!process.argv.includes('--keep-artifacts')) {
      try { fs.rmSync(temp, { recursive: true, force: true }); }
      catch (_) { console.warn('Temporary fixture cleanup was denied by the host; the OS temp cleaner can remove it later.'); }
    }
    process.exitCode = 1;
  } finally {
    await context.close(); await browser.close();
    server.kill();
  }
}
main().catch(e => { console.error(clean(e.stack || e)); process.exitCode = 1; });
