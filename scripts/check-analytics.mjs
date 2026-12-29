#!/usr/bin/env node
/**
 * Analytics gate. Runs the built site in Chromium with every request intercepted (nothing
 * reaches Google) and checks when GA4 loads and which events the site sends.
 *
 *   node scripts/check-analytics.mjs      # after npm run build; CI only
 */
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { extname, join } from 'node:path';
import { chromium } from 'playwright';

const POST = '/blog/agents-are-not-software/';
const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml' };
const exe = process.env.CHECK_SVG_CHROMIUM;
const browser = await chromium.launch(exe ? { executablePath: exe } : {});

async function open(url, { height = 800 } = {}) {
  const context = await browser.newContext({ viewport: { width: 1000, height } });
  const page = await context.newPage();
  const tags = [];
  await page.clock.install();
  await page.route('**/*', (route) => {
    const u = new URL(route.request().url());
    if (/google/.test(u.hostname)) {
      tags.push(u.href);
      return route.fulfill({ contentType: 'text/javascript', body: '' });
    }
    if (!/^(khaledzaky\.com|preview\.example|127\.0\.0\.1)$/.test(u.hostname)) return route.fulfill({ body: '' });
    let file = join('dist', decodeURIComponent(u.pathname));
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
    if (!existsSync(file)) return route.fulfill({ status: 404, contentType: 'text/html', body: readFileSync('dist/404.html') });
    return route.fulfill({ contentType: TYPES[extname(file)] || 'application/octet-stream', body: readFileSync(file) });
  });
  await page.goto(url);
  const events = (name) => page.evaluate((n) => [...(window.dataLayer || [])]
    .map((a) => [...a]).filter((a) => a[0] === 'event' && (!n || a[1] === n)).map((a) => [a[1], a[2]]), name);
  const click = (selector) => page.evaluate((s) => {
    addEventListener('click', (e) => e.preventDefault(), { once: true });
    document.querySelector(s).click();
  }, selector);
  return { page, tags, events, click, close: () => context.close() };
}

const tests = {
  async 'loads once on the live host'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    assert.equal(t.tags.length, 1);
    assert.equal(await t.page.evaluate(() => [...dataLayer].filter((a) => a[0] === 'config').length), 1);
    await t.close();
  },
  async 'never loads on localhost or a preview host'() {
    for (const host of ['http://127.0.0.1:4321', 'https://preview.example']) {
      const t = await open(host + POST);
      await t.page.clock.runFor(60_000);
      assert.deepEqual(t.tags, []);
      assert.equal(await t.page.evaluate(() => typeof window.dataLayer), 'undefined');
      await t.close();
    }
  },
  async 'never loads on /drop, still loads on the 404 page'() {
    const drop = await open('https://khaledzaky.com/drop/');
    assert.deepEqual(drop.tags, []);
    assert.ok(!/googletagmanager/.test(readFileSync('dist/drop/index.html', 'utf8')));
    await drop.close();
    const missing = await open('https://khaledzaky.com/nope/');
    assert.equal(missing.tags.length, 1);
    await missing.close();
  },
  async 'a read needs time and depth, and counts once'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    await t.page.clock.runFor(60_000);
    assert.deepEqual(await t.events('article_read_qualified'), [], 'time without depth');
    await t.page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await t.page.clock.runFor(2_000);
    assert.deepEqual(await t.events('article_read_qualified'), [['article_read_qualified', { article_slug: 'agents-are-not-software' }]]);
    await t.page.clock.runFor(120_000);
    assert.equal((await t.events('article_read_qualified')).length, 1);
    await t.close();
  },
  async 'depth without time is not a read'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    await t.page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await t.page.clock.runFor(20_000);
    assert.deepEqual(await t.events('article_read_qualified'), []);
    await t.close();
  },
  async 'hidden-tab time does not count'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    await t.page.evaluate(() => {
      scrollTo(0, document.body.scrollHeight);
      Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
    });
    await t.page.clock.runFor(120_000);
    assert.deepEqual(await t.events('article_read_qualified'), []);
    await t.close();
  },
  async 'the blog index is not an article'() {
    const t = await open('https://khaledzaky.com/blog/');
    await t.page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await t.page.clock.runFor(60_000);
    assert.deepEqual(await t.events(), []);
    await t.close();
  },
  async 'share, contact and related clicks'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    await t.click('a[href*="linkedin.com/sharing"]');
    await t.click('a[href*="twitter.com/intent"]');
    await t.page.evaluate(() => document.querySelector('article').insertAdjacentHTML('beforeend',
      '<a id="m" href="mailto:someone@example.com">m</a><a id="r" href="/blog/x/" data-related-slug="x">r</a>'));
    await t.click('#m');
    await t.click('#r');
    await t.click('a[href="/about/"], a[href="/about"]');
    const article_slug = 'agents-are-not-software';
    const sent = await t.events();
    assert.deepEqual(sent, [
      ['share_click', { network: 'linkedin', article_slug }],
      ['share_click', { network: 'x', article_slug }],
      ['contact_intent', { contact_method: 'email', article_slug }],
      ['related_article_click', { target_slug: 'x', article_slug }],
    ]);
    assert.ok(!JSON.stringify(sent).includes('@'), 'no address in any parameter');
    await t.close();
  },
  async 'links to other posts from an article body'() {
    const t = await open(`https://khaledzaky.com${POST}`);
    await t.page.evaluate(() => document.querySelector('article .prose').insertAdjacentHTML('beforeend',
      '<a id="b" href="/blog/y/">b</a><a id="s" href="#top">s</a><a id="self" href="/blog/agents-are-not-software/#x">self</a>' +
      '<a id="ext" href="https://example.com/blog/z/">ext</a>'));
    for (const id of ['#b', '#s', '#self', '#ext']) await t.click(id);
    await t.click('a[data-related-slug]');
    const article_slug = 'agents-are-not-software';
    const sent = await t.events();
    assert.deepEqual(sent[0], ['internal_post_click', { target_slug: 'y', link_location: 'article_body', article_slug }]);
    assert.equal(sent.filter((e) => e[0] === 'internal_post_click').length, 1, 'anchors, the post itself and other hosts do not count');
    assert.equal(sent.filter((e) => e[0] === 'related_article_click').length, 1, 'Read next keeps its own event');
    assert.equal(sent.length, 2);
    await t.close();
  },
  async 'links to posts from a topic page'() {
    const t = await open('https://khaledzaky.com/topics/ai-engineering/');
    const target = await t.page.evaluate(() => document.querySelector('main a[href^="/blog/"]:not([href="/blog/"])').getAttribute('href'));
    await t.click(`main a[href="${target}"]`);
    await t.click('a[href="/blog/"]');
    assert.deepEqual(await t.events(), [['internal_post_click', {
      target_slug: target.split('/')[2], link_location: 'topic_page', topic_slug: 'ai-engineering' }]]);
    await t.close();
  },
  async 'post lists outside topic pages send nothing'() {
    const t = await open('https://khaledzaky.com/blog/');
    await t.click('main a[href^="/blog/"]:not([href="/blog/"])');
    assert.deepEqual(await t.events(), []);
    await t.close();
  },
};

let failed = 0;
for (const [name, run] of Object.entries(tests)) {
  try { await run(); console.log(`ok   ${name}`); } catch (e) { failed++; console.error(`FAIL ${name}\n     ${e.message.split('\n').slice(0, 6).join('\n     ')}`); }
}
await browser.close();
console.log(`check-analytics: ${Object.keys(tests).length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
