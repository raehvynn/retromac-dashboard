// Renders each dashboard tab with the fake demo data and saves 460x980 PNGs.
//   node shots.mjs <dashboard.html> <collect.json> <hwsample.json> <outdir>
// needs: PLAYWRIGHT_NODE_MODULES (a node_modules folder holding playwright-core) and CHROME_PATH.
import { createRequire } from 'module';
import fs from 'fs';
const nm = process.env.PLAYWRIGHT_NODE_MODULES, chrome = process.env.CHROME_PATH;
if (!nm || !chrome) { console.error('set PLAYWRIGHT_NODE_MODULES and CHROME_PATH (see tools/screenshots/README.md)'); process.exit(2); }
const { chromium } = createRequire(nm.replace(/\/?$/, '/'))('playwright-core');
const [html, dataFile, sampleFile, outDir] = process.argv.slice(2);
const data = JSON.parse(fs.readFileSync(dataFile)), sample = JSON.parse(fs.readFileSync(sampleFile));
data.hw = { specs: data.hw.specs, sample };
const browser = await chromium.launch({ executablePath: chrome, args: ['--no-sandbox'] });
const page = await browser.newPage({ viewport: { width: 460, height: 980 } });
await page.goto('file://' + html);
const shots = [['list', 'screenshot'], ['cal', 'screenshot-calendar'], ['hw', 'screenshot-hardware'], ['ai', 'screenshot-ai'], ['tools', 'screenshot-toolbelt'], ['help', 'screenshot-help']];
let leaked = false;
for (const [view, name] of shots) {
  await page.evaluate(({ view, data, sample }) => { window.lastSample = sample; window.view = view; setTabs(); render(data); document.getElementById('root').scrollTop = 0; }, { view, data, sample });
  await page.waitForTimeout(400);
  // never publish a shot that shows a home path, a user name or a scratch folder
  const bad = (await page.evaluate(() => document.body.innerText)).match(/\/home\/\w+|\/tmp\/|\/Users\//g);
  if (bad) { leaked = true; console.error(name + ': private-looking text on screen:', [...new Set(bad)]); continue; }
  await page.screenshot({ path: outDir + '/' + name + '.png' });
  console.log('saved', name + '.png');
}
await browser.close();
process.exit(leaked ? 1 : 0);
