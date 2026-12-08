/**
 * Capture the kitchen tablet screens at the sizes that matter.
 *
 * The kitchen is a wall-mounted tablet, so the landscape size (1024x768) is
 * the working size and the portrait size (768x1024) is the fallback when the
 * mount is turned. Console errors are collected and printed, because a
 * broken binding is invisible in a screenshot.
 */

import { mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, 'noop.js'));
const puppeteer = require(join(HERE, 'rendertools', 'node_modules', 'puppeteer-core'));

const BASE = 'http://127.0.0.1:8417';
const OUT = join(HERE, 'kitchen-redesign');
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const TAG = process.argv[2] || 'v1';

const SHOTS = [
  ['kitchen-dashboard', '/kitchen/', 1024, 768],
  ['kitchen-dashboard-portrait', '/kitchen/', 768, 1024],
  ['kitchen-actuals', '/kitchen/actuals/6470/', 1024, 768],
  ['kitchen-actuals-portrait', '/kitchen/actuals/6470/', 768, 1024],
];

/* The last dish row has to be able to scroll clear of the action bar, so the
   bottom of the write-up screen is captured as well. */
const BOTTOM_SHOT = ['kitchen-actuals-bottom', '/kitchen/actuals/6470/', 1024, 768];

/* And the middle of it: the served figures, the leftover and the reason. */
const MIDDLE_SHOT = ['kitchen-actuals-middle', '/kitchen/actuals/6470/', 1024, 768];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/* The database is a remote pool shared with other work, and it runs out of
   connections now and then. A page that will not load is retried rather than
   treated as a broken screen. */
async function open(page, path) {
  for (let attempt = 1; attempt <= 4; attempt += 1) {
    try {
      await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0', timeout: 20000 });
      return;
    } catch (err) {
      if (attempt === 4) throw err;
      console.log(`  retry ${path} (${attempt})`);
      await wait(3000);
    }
  }
}

async function signIn(page) {
  /* The app registers a service worker that caches the shell. A stale shell
     would show the previous screen, so it is bypassed and the cache is
     cleared before anything is captured. */
  await page.setBypassServiceWorker(true);
  await page.setCacheEnabled(false);
  await page.goto(`${BASE}/accounts/login/`, { waitUntil: 'networkidle0' });
  await wait(1500);
  try {
    await page.evaluate(async () => {
      if (navigator.serviceWorker) {
        const regs = await navigator.serviceWorker.getRegistrations();
        for (const reg of regs) await reg.unregister();
      }
      if (window.caches) {
        for (const key of await caches.keys()) await caches.delete(key);
      }
    });
  } catch (err) {
    /* The worker reloads the page when it activates, which destroys the
       execution context mid-call. The bypass above is the real fix. */
  }
  await page.goto(`${BASE}/accounts/login/`, { waitUntil: 'networkidle0' });
  /* The mess manager holds RECORD_ACTUALS, so the kitchen screen renders the
     writable form. The mess admin does not, and sees the read-only view. */
  await page.type('#id_username', process.argv[3] || 'manager');
  await page.type('#id_password', 'messdemo');
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle0' }),
    page.click('button[type=submit]'),
  ]);
}

async function main() {
  mkdirSync(OUT, { recursive: true });
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--force-color-profile=srgb'],
  });
  const page = await browser.newPage();
  const problems = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error' || msg.type() === 'warning') {
      problems.push(`[${msg.type()}] ${msg.text()}`);
    }
  });
  page.on('pageerror', (err) => problems.push(`[pageerror] ${err.message}`));
  page.on('response', (res) => {
    if (res.status() >= 400) problems.push(`[http ${res.status()}] ${res.url()}`);
  });

  await signIn(page);

  for (const [name, path, width, height] of SHOTS) {
    await page.setViewport({ width, height });
    await open(page, path);
    await wait(600);
    const file = join(OUT, `${TAG}-${name}.png`);
    await page.screenshot({ path: file });
    console.log(`  ${file}`);
  }

  {
    const [name, path, width, height] = BOTTOM_SHOT;
    await page.setViewport({ width, height });
    await open(page, path);
    await wait(400);
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await wait(400);
    const file = join(OUT, `${TAG}-${name}.png`);
    await page.screenshot({ path: file });
    console.log(`  ${file}`);
  }

  {
    const [name, path, width, height] = MIDDLE_SHOT;
    await page.setViewport({ width, height });
    await open(page, path);
    await wait(400);
    await page.evaluate(() => {
      const card = document.querySelector('.k-leftover');
      if (card) card.scrollIntoView({ block: 'center' });
    });
    await wait(400);
    const file = join(OUT, `${TAG}-${name}.png`);
    await page.screenshot({ path: file });
    console.log(`  ${file}`);
  }

  /* The bindings must survive the redesign, so they are checked in the page
     rather than trusted. */
  await page.setViewport({ width: 1024, height: 768 });
  await open(page, '/kitchen/actuals/6470/');
  await wait(400);
  const bindings = await page.evaluate(() => {
    const ids = ['portion-rows', 'k-save', 'k-served', 'k-attendance', 'k-mode', 'k-leftover', 'k-leftover-flag', 'prep-summary'];
    const present = ids.filter((id) => document.getElementById(id) !== null);
    const missing = ids.filter((id) => document.getElementById(id) === null);
    const steppers = document.querySelectorAll('.k-stepper input').length;
    const stepButtons = document.querySelectorAll('button[data-step]').length;
    const rows = document.querySelectorAll('.k-row[data-dish]').length;
    const named = document.querySelectorAll('.k-row[data-dish-name]').length;
    return { present, missing, steppers, stepButtons, rows, named };
  });
  console.log('  bindings', JSON.stringify(bindings));

  /* Press the plus on the first stepper and read the summary back. */
  const stepped = await page.evaluate(() => {
    const input = document.querySelector('.k-stepper input');
    const before = input.value;
    const button = document.querySelector('button[data-step="5"]');
    button.click();
    return { before, after: input.value, summary: document.getElementById('prep-summary').textContent };
  });
  console.log('  stepper', JSON.stringify(stepped));

  /* And the save button must still be the save button. */
  const saveAttr = await page.evaluate(() => {
    const btn = document.getElementById('k-save');
    return btn ? { tag: btn.tagName, service: btn.getAttribute('data-service'), text: btn.textContent.trim() } : null;
  });
  console.log('  save', JSON.stringify(saveAttr));

  /* The tablet rules, measured rather than assumed. */
  const sizes = await page.evaluate(() => {
    const box = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return { w: Math.round(r.width), h: Math.round(r.height), font: cs.fontSize, bg: cs.backgroundColor };
    };
    return {
      stepMinus: box('.k-stepper button[data-step="-5"]'),
      stepInput: box('.k-stepper input'),
      served: box('#k-served'),
      save: box('#k-save'),
      back: box('.k-actions .k-btn'),
      dishName: box('.k-dish-name'),
      hero: box('.k-line--next .k-line-count'),
      netPill: box('#net-pill'),
    };
  });
  console.log('  sizes', JSON.stringify(sizes, null, 1));

  /* The dashboard: the board must have one live service and one hot action. */
  await open(page, '/kitchen/');
  const board = await page.evaluate(() => ({
    stops: document.querySelectorAll('.k-stop').length,
    liveMeals: document.querySelectorAll('.k-meal.is-live').length,
    next: document.querySelectorAll('.k-line--next').length,
    lines: document.querySelectorAll('.k-line').length,
    track: document.querySelector('.k-track-done') ? document.querySelector('.k-track-done').style.width : null,
  }));
  console.log('  board', JSON.stringify(board));

  if (problems.length) {
    console.log('  console problems:');
    for (const p of problems) console.log('   ', p);
  } else {
    console.log('  console clean');
  }

  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
