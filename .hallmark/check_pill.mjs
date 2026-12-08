/**
 * Capture the capture screen, and check that the status pill kept its own
 * styling rather than being handed the kitchen's.
 */

import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, 'noop.js'));
const puppeteer = require(join(HERE, 'rendertools', 'node_modules', 'puppeteer-core'));

const BASE = 'http://127.0.0.1:8417';
const OUT = join(HERE, 'console-redesign');
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function signIn(page) {
  await page.setBypassServiceWorker(true);
  await page.setCacheEnabled(false);
  await page.goto(`${BASE}/accounts/login/`, { waitUntil: 'networkidle0' });
  await page.type('#id_username', 'capture_manager');
  await page.type('#id_password', 'messdemo');
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle0' }),
    page.click('button[type=submit]'),
  ]);
}

async function main() {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--force-color-profile=srgb'],
  });
  const page = await browser.newPage();
  const problems = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') problems.push(`[error] ${msg.text()}`);
  });
  page.on('pageerror', (err) => problems.push(`[pageerror] ${err.message}`));

  await signIn(page);

  for (const [name, path, width, height] of [
    ['scan', '/scan/', 1024, 768],
    ['kitchen', '/kitchen/', 1024, 768],
  ]) {
    await page.setViewport({ width, height });
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' });
    await wait(900);
    await page.screenshot({ path: join(OUT, `fix-${name}.png`) });
    console.log(`  ${join(OUT, `fix-${name}.png`)}`);
  }

  /* The pill must keep the class its own surface gave it, and carry the
     state class on top. */
  for (const path of ['/scan/', '/kitchen/']) {
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' });
    await wait(400);
    const pill = await page.evaluate(() => {
      const el = document.getElementById('net-pill');
      if (!el) { return null; }
      const styles = window.getComputedStyle(el);
      return {
        classes: el.className,
        background: styles.backgroundColor,
        dotBackground: (() => {
          const dot = el.querySelector('.pulse-dot, .dot');
          return dot ? window.getComputedStyle(dot).backgroundColor : null;
        })(),
      };
    });
    console.log(`  ${path}  pill ${JSON.stringify(pill)}`);
  }

  console.log(problems.length ? `  problems: ${problems.join(' | ')}` : '  console clean');
  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
