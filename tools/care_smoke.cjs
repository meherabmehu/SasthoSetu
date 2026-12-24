// Local fixture only. Booking responses are simulated to keep the slot reusable.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:8765/';
async function run() {
  const browser = await chromium.launch({ executablePath: process.env.QA_CHROMIUM_PATH });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on('pageerror', error => { errors.push(error.message); console.error(error.message); });
    await page.addInitScript(url => localStorage.setItem('sasthosetu.apiBase', url + 'api/v1'), base);
    await page.route('https://fonts.googleapis.com/**', r => r.abort());
    async function layout(name) {
      for (const width of [320, 390, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 800 });
        const overflow = await page.evaluate(() => [...document.querySelectorAll('body,dialog,.card,.doctor-row,.btn')]
          .filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className));
        assert.deepEqual(overflow, [], name + ' ' + width + ' ' + overflow);
        if (process.env.QA_SCREENSHOTS && [320,1440].includes(width)) {
          await page.screenshot({ path: '.tmp/' + name + width + '.png' });
        }
      }
    }
    await page.goto(base + 'login.html');
    await page.fill('#loginEmail', 'patient@qa.example');
    await page.fill('#loginPassword', 'BrowserDemo123!');
    await page.click('#loginBtn');
    await page.waitForURL('**/index.html');
    await page.goto(base + 'triage.html');
    await page.click('#chips .chip:first-child');
    await layout('triage');
    await page.click('#langBtn');
    assert.equal(await page.inputValue('#symptoms'), 'জ্বর');
    await page.click('#chips .chip:first-child');
    assert.equal(await page.inputValue('#symptoms'), '');
    await page.fill('#symptoms', 'chest pain and difficulty breathing');
    await page.click('#submitBtn');
    await page.waitForSelector('#result .severity-5 a[href*="emergency"]', { timeout: 30000 });
    await layout('result');
    await page.fill('#symptoms', 'edited input');
    assert.equal(await page.locator('#result .severity-5').count(), 0);
    await page.goto(base + 'recommend.html');
    await page.waitForSelector('.bookBtn');
    assert.equal(await page.inputValue('#specialty'), '');
    await layout('find');
    await page.fill('#maxFee', '1');
    await page.click('#filters button[type=submit]');
    await page.click('[data-clear]');
    await page.click('.doctor-info h2 a');
    await page.waitForSelector('#profileBook');
    await layout('profile');
    await page.click('#profileBook');
    await page.waitForSelector('#bDate');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#bookingDialog', { state: 'detached' });
    await page.goto(base + 'doctors.html');
    await page.click('.bookBtn[data-doctor="qa-doctor"]');
    await page.waitForFunction(() => document.activeElement.id === 'bReason');
    await page.focus('#bDate');
    await page.keyboard.press('Shift+Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'cancelBtn');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#bookingDialog', { state: 'detached' });
    assert.equal(await page.evaluate(() => document.activeElement.dataset.doctor), 'qa-doctor');
    let posts = 0;
    await page.route('**/appointments/qa-patient', async route => {
      posts++;
      assert.equal(route.request().postDataJSON().appointment_time, '11:00');
      if (posts === 1) return route.fulfill({ status: 409, json: { detail: 'Slot unavailable' } });
      if (posts === 2) return route.abort();
      return route.fulfill({ json: { status: 'PENDING' } });
    });
    for (let i = 1; i <= 3; i++) {
      await page.click('.bookBtn');
      await page.fill('#bReason', 'Synthetic test visit');
      await layout('booking');
      await page.click('#confirmBtn');
      await page.waitForSelector('#chosenSlot');
      assert.equal(posts, i - 1);
      await page.click('#editBtn');
      await page.click('#confirmBtn');
      await layout('review');
      await page.click('#confirmBtn');
      await page.waitForSelector(i === 1 ? '#retrySlots' : '#bookingDialog a');
      assert.equal(posts, i);
      assert.match(await page.innerText('#slotStatus'), [null, /No upcoming/, /unknown/, /Pending/][i]);
      await page.click('#cancelBtn');
    }
    await page.click('#themeBtn');
    await page.click('#langBtn');
    await page.waitForSelector('html[lang=bn] .bookBtn');
    await page.click('.bookBtn');
    await page.waitForSelector('#bReason');
    await layout('bnBooking');
    assert.deepEqual(errors, []);
    console.log('Triage, directory, profile, keyboard, review, conflict and receipt checks passed.');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
