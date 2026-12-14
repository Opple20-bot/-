const { chromium, devices } = require('playwright');
const OUT='/tmp/claude-0/s/131953109001/scratchpad/shots/';
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'] });
  const page = await ctx.newPage();
  const errs=[]; page.on('pageerror', e => errs.push(e.message)); page.on('console', m => { if (m.type()==='error') errs.push(m.text()); });
  const B='http://localhost:8141/?today=';
  await page.goto(B+'2026-12-14'); await page.waitForSelector('.primary');
  await page.screenshot({ path: OUT+'01_home.png' });
  await page.click('.primary'); await page.waitForSelector('.story');
  await page.screenshot({ path: OUT+'02_story.png' });
  await page.click('.reveal'); 
  await page.screenshot({ path: OUT+'02b_story_full.png', fullPage: true });
  await page.click('.actionbar .go'); await page.waitForSelector('#outlineInput');
  await page.fill('#outlineInput', '1. 개요\n1) 개념\n2) 제정 배경\n2. 주요내용\n1) 빈 건축물법 주요 내용\n2) 비교\n3. 결론');
  await page.screenshot({ path: OUT+'03_outline_input.png' });
  await page.click('.actionbar .go'); await page.waitForSelector('.oline');
  // mark remaining as ng
  const n = await page.$$eval('.oline', els => els.length);
  for (let i=0;i<n;i++){ const on = await page.$(`.oline:nth-of-type(${i+1}) .on`); }
  await page.screenshot({ path: OUT+'04_outline_check.png' });
  // mark all unmarked as ok except index 6
  const idx = await page.$$eval('[data-om]', els => els.filter(e=>e.dataset.v==='ok').map(e=>e.dataset.om));
  for (const i of idx) { const marked = await page.$(`[data-om="${i}"].on`); const ng = await page.$(`[data-om="${i}"][data-v="ng"].on`); if (!marked && !ng) await page.click(`[data-om="${i}"][data-v="${i==='5'?'ng':'ok'}"]`); }
  await page.click('.actionbar .go'); await page.waitForSelector('.blank');
  await page.screenshot({ path: OUT+'05_cloze_start.png' });
  // answer 8 blanks: show then ok/ng alternate
  for (let i=0;i<8;i++){ await page.click('[data-act="czShow"]'); if(i===2) await page.screenshot({ path: OUT+'06_cloze_shown.png' }); await page.click(i%3===1?'[data-czv="ng"]':'[data-czv="ok"]'); }
  await page.screenshot({ path: OUT+'07_cloze_progress.png' });
  // finish remaining quickly
  for (let i=0;i<60;i++){ const s=await page.$('[data-act="czShow"]'); if(!s) break; await s.click(); await page.click(i%7===3?'[data-czv="ng"]':'[data-czv="ok"]'); }
  await page.screenshot({ path: OUT+'08_cloze_done.png' });
  await page.click('[data-act="czWrong"]'); await page.waitForTimeout(300);
  await page.screenshot({ path: OUT+'09_cloze_wrongonly.png' });
  for (let i=0;i<20;i++){ const s=await page.$('[data-act="czShow"]'); if(!s) break; await s.click(); await page.click('[data-czv="ok"]'); }
  await page.click('[data-tab="answer"]'); await page.waitForSelector('.ans');
  await page.screenshot({ path: OUT+'10_answer.png' });
  await page.evaluate(()=>window.scrollTo(0, 1500)); await page.waitForTimeout(200);
  await page.screenshot({ path: OUT+'11_answer_table.png' });
  await page.click('[data-act="finish"]'); await page.waitForSelector('.result');
  await page.screenshot({ path: OUT+'12_result.png' });
  const st = await page.evaluate(()=>localStorage.getItem('pe141.v1'));
  // next day
  await page.goto(B+'2026-12-15'); await page.waitForSelector('.list');
  await page.screenshot({ path: OUT+'13_home_next_day.png' });
  // review flow N17 on 12-15
  await page.click('.list:last-of-type [data-open="N17"]'); await page.waitForSelector('#outlineInput');
  await page.screenshot({ path: OUT+'14_review_start.png' });
  await page.goto(B+'2026-12-17'); await page.waitForSelector('.list');
  await page.screenshot({ path: OUT+'15_home_skipped_days.png' });
  await page.click('[data-hometab="all"]'); await page.screenshot({ path: OUT+'16_all.png' });
  await page.click('[data-hometab="backup"]'); await page.screenshot({ path: OUT+'17_backup.png' });
  // iPad
  const ip = await browser.newContext({ ...devices['iPad (gen 7)'] }); const pg2 = await ip.newPage();
  await pg2.goto(B+'2026-12-14'); await pg2.waitForSelector('.primary'); await pg2.click('.primary'); await pg2.click('[data-tab="answer"]');
  await pg2.screenshot({ path: OUT+'18_ipad_answer.png' });
  console.log('errors', errs); console.log(st.slice(0,400));
  await browser.close();
})();
