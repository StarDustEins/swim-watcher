import { chromium } from 'playwright';

const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream'] });
const page = await browser.newPage();
const errors = [];
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
page.on('pageerror', (e) => errors.push(String(e)));

await page.goto('http://localhost:3000/', { waitUntil: 'networkidle' });

// wait for WebRTC track + analysis loop
await page.waitForTimeout(12000);

const result = await page.evaluate(() => {
  const video = document.querySelector('video');
  const canvas = document.querySelector('canvas');
  let painted = 0, colored = 0;
  if (canvas) {
    const ctx = canvas.getContext('2d');
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] > 0) painted++;
      if (data[i + 3] > 0 && data[i] > 180 && data[i + 1] < 120) colored++; // red-ish overlay pixels
    }
  }
  return {
    videoReadyState: video?.readyState,
    videoSize: video ? `${video.videoWidth}x${video.videoHeight}` : null,
    canvasPaintedPx: painted,
    overlayRedPx: colored,
    alertRows: document.querySelectorAll('[class*="border-l-4"]').length,
    badges: [...document.querySelectorAll('[data-slot="badge"]')].map((b) => b.textContent),
  };
});
console.log(JSON.stringify(result, null, 2));
console.log('console errors:', errors.length ? errors.slice(0, 5) : 'none');
await browser.close();
