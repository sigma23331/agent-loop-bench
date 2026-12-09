const assert = require('node:assert/strict');
const { fork } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const { chromium } = require('/opt/web-verifier/node_modules/playwright-core');

function waitForPort(app) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('app did not report a port')), 10000);
    app.once('message', ({ port }) => {
      clearTimeout(timer);
      if (Number.isInteger(port) && port > 0) resolve(port);
      else reject(new Error('app reported an invalid port'));
    });
    app.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    app.once('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`app exited with status ${code}`));
    });
  });
}

async function verify() {
  let stage = 'app_start';
  let app;
  let browser;
  try {
    app = fork('/app/server.cjs', { env: { ...process.env, PORT: '0' } });
    const url = `http://127.0.0.1:${await waitForPort(app)}/`;
    const health = await fetch(url, { signal: AbortSignal.timeout(5000) });
    assert.equal(health.status, 200, 'app did not return HTTP 200');
    await health.body.cancel();
    console.log('PASS app_start');

    stage = 'browser_start';
    browser = await chromium.launch({
      executablePath: '/usr/bin/chromium',
      headless: true,
      args: ['--no-sandbox', '--disable-dev-shm-usage'],
      timeout: 15000,
    });
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    console.log(`PASS browser_start Chromium ${browser.version()}`);

    stage = 'browser_assertion';
    await page.goto(url);
    const note = page.getByRole('textbox', { name: 'Note', exact: true });
    const save = page.getByRole('button', { name: 'Save', exact: true });
    const status = page.getByRole('status');
    const first = `第一条便签 ${randomUUID()}\nSecond line`;
    const second = `Replacement ${randomUUID()}\n最后一行`;

    await note.fill(first);
    await save.click();
    await status.filter({ hasText: /^Saved$/ }).waitFor();
    await page.reload();
    assert.equal(await note.inputValue(), first, 'saved note after reload');
    console.log('PASS saved_note_survives_reload');

    await note.fill('Unsaved draft');
    await page.reload();
    assert.equal(await note.inputValue(), first, 'unsaved draft must not overwrite saved note');
    console.log('PASS unsaved_draft_discarded');

    await note.fill(second);
    await save.click();
    await status.filter({ hasText: /^Saved$/ }).waitFor();
    await page.reload();
    assert.equal(await note.inputValue(), second, 'later save must replace the original note');
    console.log('PASS replacement_save_survives_reload');
  } catch (error) {
    console.error(`FAIL ${stage}: ${error.message}`);
    process.exitCode = 1;
  } finally {
    try {
      if (browser) await browser.close();
    } finally {
      if (app) app.kill();
    }
  }
}

verify();
