// Browser regression against tools/review_server.py with synthetic users.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:8770/';
async function run() {
  const browser = await chromium.launch({ executablePath: process.env.QA_CHROMIUM_PATH });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    page.setDefaultTimeout(7000);
    const errors=[];
    page.on('pageerror', e=>{errors.push(e.message);console.error(e.message)});
    await page.route('https://fonts.googleapis.com/**', r=>r.abort());
    await page.addInitScript(url=>localStorage.setItem('sasthosetu.apiBase',url+'api/v1'),base);
    await page.goto(base+'login.html');
    await page.evaluate(async()=>{const {api}=await import('./assets/js/api.js');await api.login('doctor@qa.example','BrowserDemo123!')});
    async function layout(name) {
      for (const width of [320,390,768,1024,1440]) {
        await page.setViewportSize({width,height:850});
        const overflow=await page.evaluate(()=>[...document.querySelectorAll('body,.card,.btn,.list-item,.modal-card')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>({class:e.className,sw:e.scrollWidth,cw:e.clientWidth,children:[...e.children].filter(c=>c.scrollWidth>c.clientWidth+1).map(c=>({tag:c.tagName,id:c.id,cl:c.className,sw:c.scrollWidth,cw:c.clientWidth}))})));
        assert.deepEqual(overflow,[],name+' '+width+' '+overflow);
      }
    }
    await page.goto(base+'doctor.html');
    await page.waitForSelector('.openBtn');
    await layout('dashboard');
    await page.selectOption('#queueFilter','all');
    await page.click('.openBtn');
    await page.waitForSelector('[role=dialog]');
    await page.fill('#diagnosis','Fixture diagnosis');
    await page.fill('#exam','Fixture examination');
    await page.fill('#advice','Fixture advice');
    await page.click('#saveBtn');
    await page.waitForTimeout(100);
    await page.click('#addItem');
    const med=page.locator('.rx-med').last();
    await med.fill('Napa');
    await page.locator('.rx-freq').last().fill('1+1');
    await page.locator('.rx-dur').last().fill('5 days');
    await page.click('#issueBtn');
    await page.waitForSelector('#workspace .alert-success a[href^="verify.html#code="]');
    await layout('consultation');
    page.once('dialog', d=>d.accept());
    await page.click('#closeConsultBtn');
    await page.waitForSelector('#workspace [role=dialog]',{state:'detached'});
    assert.equal(await page.locator('.openBtn').count(),0);
    await page.goto(base+'doctor-schedule.html');
    await page.waitForSelector('.schedule-day');
    await layout('schedule');
    const future=await page.evaluate(()=>{const d=new Date();d.setDate(d.getDate()+3);return d.toLocaleDateString('en-CA',{timeZone:'Asia/Dhaka'})});
    await page.fill('#date',future);
    await page.fill('#start','13:00');
    await page.fill('#end','13:30');
    await page.click('#addBtn');
    await page.waitForSelector('.slot-pill');
    await page.goto(base+'consultations.html');
    await page.waitForSelector('.consult-row');
    assert.deepEqual(errors,[]);
    console.log('Clinician queue, notes, prescription, signature and schedule checks passed.');
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1});
