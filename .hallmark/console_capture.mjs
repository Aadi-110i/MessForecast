/**
 * Capture the new console screens: the people screen and the strength
 * screen, at the width a manager works at.
 *
 * The kitchen capture script already shows the pattern; this one is the
 * same thing for the console.
 */

import { mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, 'noop.js'));
const puppeteer = require(join(HERE, 'rendertools', 'node_modules', 'puppeteer-core'));

const BASE = 'http://127.0.0.1:8417';
const OUT = join(HERE, 'console-redesign');
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const TAG = process.argv[2] || 'v1';
const USER = process.argv[3] || 'capture_manager';

const SHOTS = [
  ['people', '/console/people/', 1440, 900],
  ['people-narrow', '/console/people/', 900, 1200],
  ['strength', '/console/strength/', 1440, 900],
  ['strength-narrow', '/console/strength/', 900, 1200],
  ['settings', '/console/settings/', 1440, 900],
  ['dashboard', '/dashboard/', 1440, 900],
];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function signIn(page) {
  await page.setBypassServiceWorker(true);
  await page.setCacheEnabled(false);
  await page.goto(`${BASE}/accounts/login/`, { waitUntil: 'networkidle0' });
  await page.evaluate(async () => {
    if (navigator.serviceWorker) {
      const regs = await navigator.serviceWorker.getRegistrations();
      for (const reg of regs) await reg.unregister();
    }
    if (window.caches) {
      for (const key of await caches.keys()) await caches.delete(key);
    }
  });
  await page.type('#id_username', USER);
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
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' });
    await wait(600);
    const file = join(OUT, `${TAG}-${name}.png`);
    await page.screenshot({ path: file });
    console.log(`  ${file}`);
  }

  /* The live figures must refresh themselves. */
  await page.setViewport({ width: 1440, height: 900 });
  await page.goto(`${BASE}/console/strength/`, { waitUntil: 'networkidle0' });
  await wait(400);
  const live = await page.evaluate(() => {
    const fetchUrl = document.querySelector('script:not([src])');
    const text = document.getElementById('strength-live-count');
    const bar = document.getElementById('strength-live-bar');
    const meter = document.querySelector('.c-meter-fill');
    return {
      liveCount: text ? text.textContent.trim() : null,
      barFill: bar ? bar.style.getPropertyValue('--fill') : null,
      meters: document.querySelectorAll('.c-meter-fill').length,
      liveRows: document.querySelectorAll('[data-strength-scanned]').length,
      hallRows: document.querySelectorAll('[data-hall-scanned]').length,
      hasScript: !!fetchUrl,
    };
  });
  console.log('  strength', JSON.stringify(live));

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
