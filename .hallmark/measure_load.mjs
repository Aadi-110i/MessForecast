/**
 * What the browser actually downloads for the sign-in screen.
 *
 * The server answers the login page in a few milliseconds, so what the
 * reader waits for is the bytes: the stylesheets, the fonts and the
 * photograph behind the form.
 */

import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, 'noop.js'));
const puppeteer = require(join(HERE, 'rendertools', 'node_modules', 'puppeteer-core'));

const BASE = 'http://127.0.0.1:8417';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const PAGES = [
  ['sign in', '/accounts/login/', false],
  ['register', '/accounts/register/', false],
  ['landing', '/', false],
  ['console', '/dashboard/', true],
  ['kitchen', '/kitchen/', true],
];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function signIn(page) {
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

  for (const [label, path, needsSignIn] of PAGES) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.setCacheEnabled(false);
    await page.setBypassServiceWorker(true);

    if (needsSignIn) {
      await signIn(page);
    }

    const bytes = new Map();
    let total = 0;

    page.on('response', async (res) => {
      try {
        const length = Number(res.headers()['content-length'] || 0);
        bytes.set(res.url(), length);
        total += length;
      } catch (err) {
        /* the response body is not always available */
      }
    });

    const started = Date.now();
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' });
    const elapsed = Date.now() - started;

    const paint = await page.evaluate(() => {
      const nav = performance.getEntriesByType('navigation')[0];
      const resources = performance
        .getEntriesByType('resource')
        .map((r) => ({ name: r.name, start: Math.round(r.startTime), end: Math.round(r.responseEnd) }))
        .sort((a, b) => b.end - a.end)
        .slice(0, 5);
      return {
        domContentLoaded: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
        load: nav ? Math.round(nav.loadEventEnd) : null,
        resources,
      };
    });

    const biggest = [...bytes.entries()]
      .filter(([, size]) => size > 0)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4);

    console.log(`\n${label}  (${path})`);
    console.log(`  transferred : ${(total / 1024).toFixed(0)} KB over ${bytes.size} requests`);
    console.log(`  load        : ${paint.load} ms   dom ready ${paint.domContentLoaded} ms`);
    for (const [url, size] of biggest) {
      console.log(`    ${(size / 1024).toFixed(0).padStart(5)} KB  ${url.replace(BASE, '')}`);
    }
    console.log('  last resources:');
    for (const r of paint.resources) {
      console.log(`    ${String(r.end).padStart(5)} ms  ${r.name.replace(BASE, '')}`);
    }
    if (label === 'sign in') {
      console.log('  every request:');
      for (const [url, size] of [...bytes.entries()].sort((a, b) => b[1] - a[1])) {
        console.log(`    ${(size / 1024).toFixed(0).padStart(5)} KB  ${url.replace(BASE, '')}`);
      }
    }
    await page.close();
  }

  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
