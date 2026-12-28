import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { KEY, allowed, main, recentUrls } from './indexnow.mjs';

const S = 'https://khaledzaky.com';
const now = Date.parse('2026-12-24T21:00:00Z');
const sitemap = `<urlset><url><loc>${S}/</loc></url>
<url><loc>${S}/blog/new/</loc><lastmod>2026-12-24</lastmod></url>
<url><loc>${S}/blog/old/</loc><lastmod>2026-12-20</lastmod></url>
<url><loc>${S}/blog/future/</loc><lastmod>2027-01-01</lastmod></url></urlset>`;

test('only recent posts are sent', () => assert.deepEqual(recentUrls(sitemap, now), [`${S}/blog/new/`]));

test('only public pages on this site are allowed', () => {
  assert.ok(allowed(`${S}/topics/ai-governance/`));
  for (const url of [`${S}/drop/`, `${S}/drop`, 'http://khaledzaky.com/', 'https://example.com/', 'nonsense']) assert.ok(!allowed(url), url);
});

test('the key file is served and matches', () => {
  assert.match(KEY, /^[a-f0-9]{32}$/);
  assert.equal(readFileSync(new URL(`../public/${KEY}.txt`, import.meta.url), 'utf8'), KEY);
});

test('sends the documented request', async () => {
  let sent;
  await main([`${S}/a/`, `${S}/drop/`], { log() {}, fetcher: async (url, init) => { sent = { url, body: JSON.parse(init.body) }; return { status: 202 }; } });
  assert.equal(sent.url, 'https://api.indexnow.org/indexnow');
  assert.deepEqual(sent.body, { host: 'khaledzaky.com', key: KEY, keyLocation: `${S}/${KEY}.txt`, urlList: [`${S}/a/`] });
});

test('no failure escapes: network down, refused, missing sitemap', async () => {
  const lines = [];
  const log = (l) => lines.push(l);
  await main([`${S}/a/`], { log, fetcher: async () => { throw new Error('offline'); } });
  await main([`${S}/a/`], { log, fetcher: async () => ({ status: 403 }) });
  await main([], { log, sitemap: '/nope.xml', fetcher: () => assert.fail('must not send') });
  assert.equal(lines.filter((l) => /deploy is unaffected/.test(l)).length, 3);
});

test('nothing recent means no request', async () => {
  const file = join(mkdtempSync(join(tmpdir(), 'indexnow-')), 's.xml');
  writeFileSync(file, '<urlset></urlset>');
  await main([], { log() {}, sitemap: file, fetcher: () => assert.fail('must not send') });
});
