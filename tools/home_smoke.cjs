// Run with Playwright for Node against the disposable tools/review_server.py fixture.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:8765/';

async function checkLayout(page) {
  for (const width of [320, 360, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    const overflow = await page.evaluate(() =>
      [...document.querySelectorAll('body, .navlink, .role-door, .tab, .header-inner, .btn, .service-link')]
        .filter(el => el.scrollWidth > el.clientWidth + 1)
        .map(el => el.className)
    );
    assert.deepEqual(overflow, [], page.url() + ' at ' + width);
  }
}

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.QA_CHROMIUM_PATH });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(url => localStorage.setItem('sasthosetu.apiBase', url + 'api/v1'), base);
    await page.route('https://fonts.googleapis.com/**', request => request.abort());

    await page.goto(base + 'index.html');
    await page.waitForSelector('#actions a');
    await checkLayout(page);
    await page.click('#actions a:nth-child(2)');
    await page.fill('#regName', 'New User');
    await page.click('#langBtn');
    assert.equal(await page.inputValue('#regName'), 'New User');
    assert.equal(await page.getAttribute('html', 'lang'), 'en');
    await page.click('#themeBtn');
    assert.equal(await page.getAttribute('html', 'data-theme'), 'dark');
    await checkLayout(page);
    await page.click('#doorDoctor');
    await page.focus('#dTabLogin');
    await page.keyboard.press('ArrowRight');
    await page.waitForSelector('#dRegName');
    await checkLayout(page);

    await page.goto(base + 'index.html');
    await page.click('#actions a:first-child');
    await page.waitForURL('**/login.html?next=triage.html');
    await page.fill('#loginEmail', 'patient@qa.example');
    await page.fill('#loginPassword', 'BrowserDemo123!');
    await page.click('#loginBtn');
    await page.waitForURL('**/triage.html');
    await page.waitForSelector('#symptoms');
    await page.goto(base + 'index.html');
    await page.waitForSelector('#nextVisit h2');
    assert.match(await page.innerText('#nextVisit'), /2099, 10:00/);
    assert.equal(await page.locator('#primaryNav a').count(), 5);
    await checkLayout(page);
    await page.click('#primaryNav a:nth-child(2)');
    await page.waitForSelector('a[href="skin.html"]');
    await checkLayout(page);
    await page.click('#langBtn');
    await page.waitForSelector('html[lang=bn] #primaryNav');
    await checkLayout(page);
    await page.goto(base + 'appointments.html');
    await page.waitForSelector('#list article');
    await checkLayout(page);

    let attempts = 0;
    await page.route('**/appointments/patient/*', route =>
      route.fulfill(++attempts === 1 ? { status: 503, json: { detail: 'Unavailable' } } : { json: [] })
    );
    await page.goto(base + 'index.html');
    await page.click('#nextVisit button');
    await page.waitForSelector('#nextVisit a[href="recommend.html"]');
    assert.equal(attempts, 2);
    const offline = await browser.newContext();
    const visitor = await offline.newPage();
    await visitor.route('https://fonts.googleapis.com/**', request => request.abort());
    await visitor.goto(base + 'index.html');
    await visitor.evaluate(() => navigator.serviceWorker.ready);
    await visitor.waitForFunction(() => !!navigator.serviceWorker.controller);
    await offline.setOffline(true);
    await visitor.goto(base + 'login.html?tab=register');
    await visitor.locator('#regName').waitFor({ timeout: 5000 });
    await offline.close();
    assert.deepEqual(errors, []);
    console.log('Home, registration, sign-in, care directory and visit checks passed.');
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
