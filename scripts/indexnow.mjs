#!/usr/bin/env node
/**
 * Tells IndexNow (Bing and others) which pages changed. CodeBuild runs it last, after the
 * deploy is live. It is a courtesy ping: every failure is logged and ignored, and it always
 * exits 0, so it can never fail a deploy.
 *
 *   node scripts/indexnow.mjs              posts dated or updated in the last two days
 *   node scripts/indexnow.mjs <url> ...    these pages instead (new, changed or redirected)
 *   INDEXNOW_DRY_RUN=1                     print, don't send
 *
 * The key is public by design: the engines read it at /<key>.txt to see that whoever sends
 * a ping also controls the site.
 */
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const HOST = 'khaledzaky.com';
export const KEY = '7c589aa4d09e805b1c10b2286bf69c27';
const DAY = 86_400_000;

/** Sitemap URLs whose lastmod is within two days of now. Only posts carry a lastmod. */
export function recentUrls(sitemap, now = Date.now()) {
  return [...sitemap.matchAll(/<url>([\s\S]*?)<\/url>/g)].flatMap(([, entry]) => {
    const loc = entry.match(/<loc>([^<]+)</)?.[1];
    const age = now - Date.parse(entry.match(/<lastmod>([^<]+)</)?.[1] ?? '');
    return loc && age >= 0 && age < 2 * DAY ? [loc.replaceAll('&amp;', '&')] : [];
  });
}

/** Public pages on this site only. */
export const allowed = (url) => {
  try {
    const { protocol, host, pathname } = new URL(url);
    return protocol === 'https:' && host === HOST && !/^\/drop(\/|$)/.test(pathname);
  } catch { return false; }
};

export async function main(args, { fetcher = fetch, log = console.log, sitemap = 'dist/sitemap-0.xml' } = {}) {
  try {
    const urlList = (args.length ? args : recentUrls(readFileSync(sitemap, 'utf8'))).filter(allowed);
    if (!urlList.length) return log('indexnow: nothing changed in the last two days');
    log(`indexnow: ${urlList.length} page(s)\n  ${urlList.join('\n  ')}`);
    if (process.env.INDEXNOW_DRY_RUN) return;
    const res = await fetcher('https://api.indexnow.org/indexnow', {
      method: 'POST',
      headers: { 'content-type': 'application/json; charset=utf-8' },
      body: JSON.stringify({ host: HOST, key: KEY, keyLocation: `https://${HOST}/${KEY}.txt`, urlList }),
      signal: AbortSignal.timeout(10_000),
    });
    log(`indexnow: HTTP ${res.status}${[200, 202].includes(res.status) ? ' (received)' : ' (not accepted; the deploy is unaffected)'}`);
  } catch (e) {
    log(`indexnow: skipped, ${e.message} (the deploy is unaffected)`);
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  await main(process.argv.slice(2));
  process.exit(0);
}
