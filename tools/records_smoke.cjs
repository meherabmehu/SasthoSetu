// Run on a new tools/review_server.py instance with QA_PORT=8767.
// All account and booking writes use that disposable database.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:8767/';
async function run() {
  const browser = await chromium.launch({ executablePath: process.env.QA_CHROMIUM_PATH });
  try {
    const errors = [];
    async function signIn(role) {
      const page = await browser.newPage({ serviceWorkers: 'block' });
      page.setDefaultTimeout(6000);
      page.on('pageerror', e => { errors.push(e.message); console.error(e.message); });
      await page.route('https://fonts.googleapis.com/**', r => r.abort());
      await page.addInitScript(url => localStorage.setItem('sasthosetu.apiBase', url + 'api/v1'), base);
      await page.goto(base + 'login.html');
      await page.evaluate(async role => {
        const { api } = await import('./assets/js/api.js');
        await api.login(role + '@qa.example', 'BrowserDemo123!');
      }, role);
      return page;
    }
    const doctor = await signIn('doctor');
    const page = await signIn('patient');
    async function layout(name) {
      for (const width of [320, 390, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 856 });
        const overflow = await page.evaluate(() => [...document.querySelectorAll('body,.card,.tab,.btn,.rx-sheet,#messages')]
          .filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName));
        assert.deepEqual(overflow, [], name + ' ' + width + ': ' + overflow);
        if (process.env.QA_SCREENSHOTS && [320,1440].includes(width)) {
          await page.screenshot({ path: '.tmp/' + name + width + '.png' });
        }
      }
    }
    const visit = await doctor.evaluate(async () => {
      const { api } = await import('./assets/js/api.js');
      const c = await api.post('/consultations', { appointment_id: 'qa-appointment' });
      await api.post('/consultations/' + c.id + '/messages', { body: 'Fixture greeting' });
      return c.id;
    });
    await page.goto(base + 'consultations.html');
    await page.click('.consult-row');
    await page.fill('#msgInput', 'Fixture response');
    await page.click('#langBtn');
    assert.equal(await page.inputValue('#msgInput'), 'Fixture response');
    await page.click('#sendBtn');
    await page.waitForSelector('.bubble-own');
    await layout('thread');
    await doctor.evaluate(async id => {
      const { api } = await import('./assets/js/api.js');
      await api.patch('/consultations/' + id, { diagnosis: 'Test note', advice: 'Fixture advice' });
      await api.post('/prescriptions/issue', { consultation_id: id, items: [
        { medicine_name: 'Fixture item', frequency: 'Test frequency', duration: 'Test duration' },
      ] });
      await api.post('/consultations/' + id + '/close', {});
    }, visit);
    await page.click('#backBtn');
    await page.click('.consult-row');
    await page.waitForSelector('#summary a');
    assert.match(await page.innerText('#summary'), /Fixture advice/);
    assert.equal(await page.isVisible('#sendForm'), false);
    await page.click('#summary a');
    await page.click('#rx summary');
    await layout('records');
    await page.click('#rx .record-actions a');
    await page.waitForSelector('.rx-sheet');
    assert.equal(page.url(), base + 'verify.html');
    assert.match(await page.innerText('.rx-sheet'), /Test frequency/);
    await layout('verify');
    await page.fill('#code', 'TESTINVALID');
    assert.equal(await page.locator('.rx-sheet').count(), 0);
    await page.click('#verifyBtn');
    await page.waitForSelector('#result .alert-danger');
    await page.goto(base + 'records.html');
    await page.focus('#rxTab');
    await page.keyboard.press('ArrowRight');
    await page.click('#labs a[href="labs.html"]');
    await page.click('button[data-id="qa-cbc"]');
    await page.waitForSelector('[data-consent]');
    await page.click('[data-consent]');
    await page.waitForSelector('[data-share=false]');
    await layout('labs');
    await page.click('[data-pay-lab]');
    await page.click('[data-status=COMPLETED]');
    await page.waitForFunction(() => document.querySelector('#labPaymentSimulator').textContent === 'DEMO: COMPLETED');
    await page.context().setOffline(true);
    await page.click('#rxTab');
    await page.waitForSelector('#rx [data-retry]');
    await page.context().setOffline(false);
    await page.click('#rx [data-retry]');
    await page.waitForSelector('#rx summary');
    await page.click('#langBtn');
    await page.waitForSelector('html[lang=bn] #rx summary');
    await layout('bnRecords');
    await page.click('#themeBtn');
    const image = { name: 'fixture.png', mimeType: 'image/png', buffer: await page.locator('.brand-mark').screenshot() };
    let available = false;
    await page.route('**/ai/*-check/status', route => route.fulfill({ json: { available } }));
    await page.route('**/ai/*-check', route => route.fulfill({ json: {
      band: 'doctor_review', advice: 'Sample result', advice_bn: 'নমুনা ফল', disclaimer: 'Demo only',
      recommended_specialty: 'Medicine', findings: [{ name_en: 'Fixture', likelihood: .5 }],
      differential: [{ name_en: 'Fixture', likelihood: .5 }],
    } }));
    for (const kind of ['skin','eye','oral','xray']) {
      await page.goto(base + kind + '.html');
      if (!available) {
        await page.waitForSelector('#modelNotice button');
        assert.equal(await page.isDisabled('#photo'), true);
        available = true;
        await page.click('#modelNotice button');
      }
      await page.waitForSelector('#photo:enabled');
      await page.setInputFiles('#photo', { ...image, buffer: Buffer.from('invalid') });
      await page.waitForSelector('#skinError:not(:empty)');
      await page.setInputFiles('#photo', image);
      await page.waitForSelector('#preview:not([hidden])');
      await page.click('#langBtn');
      await page.click('#submitBtn');
      await page.waitForSelector('.finding');
      await layout(kind);
      await page.click('#removeImage');
      assert.equal(await page.isVisible('#result'), false);
      assert.equal(await page.isDisabled('#submitBtn'), true);
    }
    assert.deepEqual(errors, []);
    console.log('Consultations, records, verification, labs, offline reads and four screening flows passed.');
  } finally { await browser.close(); }
}
run().catch(error => {console.error(error);process.exitCode = 1;});
