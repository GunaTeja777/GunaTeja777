// Re-take the screenshots used as card art: node scripts/shots.cjs [slug ...]  (needs Playwright + Chromium, and Pillow)
// Each project's page is captured at 1280x800 and saved as assets/shots/<slug>.jpg, 640x400.
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const path = require('path');
const root = path.resolve(__dirname, '..');
const all = JSON.parse(execFileSync('python3', [path.join(__dirname, 'build.py'), 'shots'], { encoding: 'utf8' }));
const only = process.argv.slice(2);
const pages = Object.fromEntries(Object.entries(all).filter(([slug]) => !only.length || only.includes(slug)));
(async () => {
  const browser = await chromium.launch();
  for (const [slug, url] of Object.entries(pages)) {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
    try {
      await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 }).catch(() => page.waitForTimeout(3000));
      // close cookie banners so they don't end up in the art
      for (const name of [/reject all/i, /decline/i, /accept all/i, /^accept$/i, /got it/i]) {
        const b = page.getByRole('button', { name }).first();
        if (await b.isVisible().catch(() => false)) { await b.click().catch(() => {}); break; }
      }
      await page.waitForTimeout(3500); // let intro animations settle
      const png = path.join(root, 'assets', 'shots', `${slug}.png`);
      await page.screenshot({ path: png });
      execFileSync('python3', ['-c', `from PIL import Image; import sys, os
im = Image.open(sys.argv[1]).convert("RGB").resize((640, 400), Image.LANCZOS)
im.save(sys.argv[1][:-4] + ".jpg", quality=74, optimize=True, progressive=True); os.remove(sys.argv[1])`, png]);
      console.log('ok  ', slug, url);
    } catch (e) { console.log('FAIL', slug, url, e.message.split('\n')[0]); }
    await page.close();
  }
  await browser.close();
})();
