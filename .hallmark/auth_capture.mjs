/**
 * Capture the signed-out screens: the sign-in pass and the register screen.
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

const SHOTS = [
  ['sign-in', '/accounts/login/', 1440, 900],
  ['register', '/accounts/register/', 1440, 900],
];

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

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

  for (const [name, path, width, height] of SHOTS) {
    await page.setViewport({ width, height });
    await page.setCacheEnabled(false);
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' });
    await wait(1200);
    const file = join(OUT, `v4-${name}.png`);
    await page.screenshot({ path: file });
    console.log(`  ${file}`);
  }

  console.log(problems.length ? `  problems: ${problems.join(' | ')}` : '  console clean');
  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
