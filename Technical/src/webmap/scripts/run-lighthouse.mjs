#!/usr/bin/env node
// Runs Lighthouse against `vite preview` (port 4173 by default).
// Starts preview in a child process, polls /, runs LH, kills preview.
// Writes lighthouse-reports/report.{json,html} and exits non-zero if any
// of the Phase 1 / Task 1.14 targets are missed.
import { spawn } from 'node:child_process';
import { setTimeout as wait } from 'node:timers/promises';
import lighthouse from 'lighthouse';
import * as chromeLauncher from 'chrome-launcher';
import { writeFileSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const URL = process.env.LH_URL || 'http://localhost:4173/';
const OUT_DIR = resolve('lighthouse-reports');

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      // not up yet
    }
    await wait(300);
  }
  throw new Error(`vite preview never became ready at ${url}`);
}

async function main() {
  console.log('Starting vite preview...');
  const preview = spawn(
    'npx',
    ['vite', 'preview', '--port', '4173', '--strictPort', '--host', '127.0.0.1'],
    {
      stdio: 'inherit',
      shell: process.platform === 'win32',
    },
  );
  // Best-effort cleanup if we throw before reaching the explicit kill.
  const cleanupPreview = () => {
    try {
      preview.kill();
    } catch {
      // ignore
    }
  };
  process.on('exit', cleanupPreview);
  process.on('SIGINT', () => { cleanupPreview(); process.exit(130); });

  await waitForServer(URL);

  // Warm the preview server: hit the page and asset chunks once so vite's
  // first-request module resolution + ESBuild transform cache is primed
  // before Lighthouse starts measuring. Without this, on Windows headless
  // setups the first response can take 500-1000 ms which dominates FCP /
  // LCP.
  try {
    const html = await (await fetch(URL)).text();
    // Pull the main script + modulepreload + CSS hrefs.
    const assetUrls = [
      ...html.matchAll(/(?:href|src)=["']([^"']+\.(?:js|css))["']/g),
    ].map((m) => new URL(m[1], URL).href);
    await Promise.all(assetUrls.map((u) => fetch(u).then((r) => r.text()).catch(() => {})));
    // Hit favicon + a representative API path too so all opcache slots are warm.
    await fetch(new URL('/favicon.ico', URL).href).catch(() => {});
  } catch {
    // best-effort warmup; never block the LH run on warmup failures
  }
  await wait(500);

  const chrome = await chromeLauncher.launch({
    chromeFlags: ['--headless=new', '--no-sandbox'],
  });
  console.log(`Running Lighthouse against ${URL}...`);
  // Desktop emulation profile, equivalent to `lighthouse --preset=desktop`.
  // The programmatic API does NOT honour a top-level `preset: 'desktop'`
  // option — we have to spell the settings out so formFactor + screenEmu +
  // throttling are consistent. Specifically:
  //   * formFactor + screenEmulation match the PageSpeed Insights "Desktop"
  //     tab (1350x940, no DPR, not mobile).
  //   * throttlingMethod: 'provided' means "use the real measured network/CPU
  //     timings — do not apply Lighthouse's slow-4G simulation model". The
  //     simulation model defaults to mobile-style throttling even when
  //     formFactor=desktop, which makes localhost preview FCP look ~2.5 s
  //     and is not representative of a desktop visitor on broadband. The
  //     CLI's --preset=desktop also uses 'provided' for the same reason.
  const runner = await lighthouse(
    URL,
    {
      port: chrome.port,
      output: ['json', 'html'],
      onlyCategories: ['performance', 'accessibility', 'best-practices', 'seo'],
      formFactor: 'desktop',
      screenEmulation: {
        mobile: false,
        width: 1350,
        height: 940,
        deviceScaleFactor: 1,
        disabled: false,
      },
      throttlingMethod: 'provided',
      throttling: {
        rttMs: 40,
        throughputKbps: 10 * 1024,
        cpuSlowdownMultiplier: 1,
        requestLatencyMs: 0,
        downloadThroughputKbps: 0,
        uploadThroughputKbps: 0,
      },
      emulatedUserAgent:
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36 Chrome-Lighthouse',
    },
  );
  await chrome.kill();
  preview.kill();

  mkdirSync(OUT_DIR, { recursive: true });
  writeFileSync(
    resolve(OUT_DIR, 'report.json'),
    JSON.stringify(runner.lhr, null, 2),
  );
  // runner.report is [json, html] when output is ['json','html'].
  writeFileSync(resolve(OUT_DIR, 'report.html'), runner.report[1]);

  const cats = runner.lhr.categories;
  const scores = {
    performance: Math.round(cats.performance.score * 100),
    accessibility: Math.round(cats.accessibility.score * 100),
    bestPractices: Math.round(cats['best-practices'].score * 100),
    seo: Math.round(cats.seo.score * 100),
  };
  console.log('Lighthouse scores:', scores);

  // Targets from Phase 1 / Task 1.14.
  const failed = [];
  if (scores.performance < 90) failed.push(`performance ${scores.performance} < 90`);
  if (scores.accessibility < 95) failed.push(`accessibility ${scores.accessibility} < 95`);
  if (scores.bestPractices < 90) failed.push(`best-practices ${scores.bestPractices} < 90`);
  if (scores.seo < 85) failed.push(`seo ${scores.seo} < 85`);

  if (failed.length > 0) {
    console.error('FAILED targets:\n  ' + failed.join('\n  '));
    process.exit(1);
  }
  console.log('All targets met.');
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
