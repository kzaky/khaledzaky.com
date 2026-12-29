#!/usr/bin/env node
/**
 * Canonical-URL gate, run after `npm run build` in CI. Exits 1 when dist/ breaks the
 * public URL contract (https apex, trailing slash, one URL per page):
 *
 *   sitemap   every <loc> is unique, canonical, built, indexable and self-canonical;
 *             every indexable canonical page is listed; lastmod is a real, past date
 *   robots    robots.txt names the sitemap index and that index names a built child
 *   metadata  every indexable page has its own title and description
 *   schema    JSON-LD parses, its URLs are canonical and resolve to a built file, Khaled is
 *             one person with one @id, and a post's headline and dates match the page
 *   feed      every RSS item is a built, indexable page
 *   llms      every /llms.txt link is a built, indexable, canonical page (or the feed), and
 *             it lists exactly the posts the sitemap lists
 *   private   /drop appears in no sitemap, feed, llms.txt or JSON-LD
 *   links     internal page links use the canonical form and resolve to a built page
 *
 * CI only on purpose: it does not run in CodeBuild, so it can block a pull request but
 * never the deploy of a post the pipeline already published.
 *
 *   node scripts/check-seo.mjs [dist-dir]
 */
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { canonicalHref } from '../src/lib/canonical-href.mjs';

const SITE = 'https://khaledzaky.com';
const dist = process.argv[2] || 'dist';
if (!existsSync(join(dist, 'index.html'))) {
  console.error(`check-seo: ${dist}/index.html not found, run the build first`);
  process.exit(2);
}

const failures = [];
const read = (p) => readFileSync(join(dist, p), 'utf8');
const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
  e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]);
const files = new Set(walk(dist).map((f) => relative(dist, f).split(sep).join('/')));
const ENTITIES = { '&amp;': '&', '&#38;': '&', '&quot;': '"', '&#39;': "'" };
// One pass, so "&amp;quot;" becomes "&quot;" and is not decoded a second time.
const decode = (s) => s.replace(/&(?:amp|#38|quot|#39);/g, (entity) => ENTITIES[entity]);

/** The dist/ file a site URL is served from, or null when the URL is not a built file. */
function fileFor(url) {
  let path;
  try { path = decodeURIComponent(new URL(url, SITE).pathname).slice(1); } catch { return null; }
  const file = path === '' || path.endsWith('/') ? `${path}index.html` : path;
  return files.has(file) ? file : null;
}

// Pages. Hand-made standalone HTML (the teaching slides) has no canonical and is left out.
const pages = new Map();
for (const f of files) {
  if (!f.endsWith('.html') || f === '404.html') continue;
  const html = read(f);
  const canonical = html.match(/<link rel="canonical" href="([^"]+)"/)?.[1];
  if (canonical) pages.set(f, { html, canonical: decode(canonical), noindex: /<meta name="robots" content="[^"]*noindex/.test(html) });
}

// robots.txt -> index -> child
if (!read('robots.txt').split('\n').includes(`Sitemap: ${SITE}/sitemap-index.xml`)) failures.push('robots.txt does not name the sitemap index');
const locsOf = (xml) => [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => decode(m[1]));
const children = files.has('sitemap-index.xml') ? locsOf(read('sitemap-index.xml')) : [];
if (!children.length) failures.push('sitemap-index.xml is missing or empty');

const listed = new Set();
const now = Date.now();
for (const child of children) {
  const file = fileFor(child);
  if (!file) { failures.push(`sitemap index names ${child}, which was not built`); continue; }
  for (const [, entry] of read(file).matchAll(/<url>([\s\S]*?)<\/url>/g)) {
    const [loc] = locsOf(entry);
    if (listed.has(loc)) failures.push(`sitemap lists ${loc} twice`);
    listed.add(loc);
    const page = pages.get(fileFor(loc));
    if (!loc.startsWith(`${SITE}/`) || canonicalHref(loc) !== loc) failures.push(`sitemap URL is not canonical: ${loc}`);
    if (!page) failures.push(`sitemap URL is not a built page: ${loc}`);
    else if (page.noindex) failures.push(`sitemap URL is noindex: ${loc}`);
    else if (page.canonical !== loc) failures.push(`sitemap URL ${loc} has canonical ${page.canonical}`);
    const lastmod = entry.match(/<lastmod>([^<]+)</)?.[1];
    if (lastmod && !(Date.parse(lastmod) <= now)) failures.push(`sitemap lastmod is invalid or in the future: ${loc} ${lastmod}`);
  }
}

const PERSON_ID = `${SITE}/about/#person`;
const SCHEMA_URLS = ['url', 'item', '@id', 'image'];
// The characters between tags, for comparing with JSON-LD; never written anywhere.
const text = (s) => decode([...s.matchAll(/(?:^|>)([^<]*)/g)].map((m) => m[1]).join('')).replace(/\s+/g, ' ').trim();
const ours = (v) => typeof v === 'string' && /^https?:\/\/(www\.)?khaledzaky\.com([/?#]|$)/i.test(v);
const seen = { title: new Map(), description: new Map() };
let personDefined = false;

/** Problems in one JSON-LD node, checked recursively by the caller. */
function checkNode(file, node, html) {
  for (const key of SCHEMA_URLS) {
    const value = node[key];
    if (!ours(value)) continue;
    if (canonicalHref(value) !== value) failures.push(`${file}: JSON-LD ${key} is not canonical: ${value}`);
    else if (!fileFor(value)) failures.push(`${file}: JSON-LD ${key} does not resolve: ${value}`);
    if (/^\/drop(\/|$)/.test(new URL(value).pathname)) failures.push(`${file}: JSON-LD names the private page`);
  }
  if (node['@type'] === 'Person' && node.name === 'Khaled Zaky') {
    if (node['@id'] !== PERSON_ID) failures.push(`${file}: JSON-LD Khaled Zaky has @id ${node['@id']}, expected ${PERSON_ID}`);
    if (file === 'about/index.html' && node.jobTitle) personDefined = true;
  }
  if (node['@type'] === 'BlogPosting' && node.mainEntityOfPage) {
    const h1 = text(html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)?.[1] ?? '');
    if (String(node.headline).replace(/\s+/g, ' ').trim() !== h1) failures.push(`${file}: JSON-LD headline differs from the h1`);
    const [published, modified] = [Date.parse(node.datePublished), Date.parse(node.dateModified)];
    if (!(modified >= published)) failures.push(`${file}: JSON-LD dates are missing or out of order: ${node.datePublished}, ${node.dateModified}`);
    const shown = Date.parse(`${text(html.match(/<time[^>]*>([\s\S]*?)<\/time>/)?.[1] ?? '')} UTC`);
    if (new Date(shown || 0).toISOString().slice(0, 10) !== new Date(published || 0).toISOString().slice(0, 10)) failures.push(`${file}: the date shown differs from JSON-LD datePublished`);
    if (!node.author?.name || !node.image) failures.push(`${file}: JSON-LD BlogPosting needs an author and an image`);
  }
}

let links = 0;
for (const [file, { html, canonical, noindex }] of pages) {
  if (!noindex && !listed.has(canonical)) failures.push(`${file}: indexable page is missing from the sitemap`);
  const og = html.match(/<meta property="og:url" content="([^"]+)"/)?.[1];
  if (og && decode(og) !== canonical) failures.push(`${file}: og:url ${og} differs from canonical ${canonical}`);
  if (!noindex) {
    const found = {
      title: html.match(/<title>([\s\S]*?)<\/title>/)?.[1],
      description: html.match(/<meta name="description" content="([^"]*)"/)?.[1],
    };
    for (const [key, value] of Object.entries(found)) {
      if (!value?.trim()) failures.push(`${file}: ${key} is empty`);
      else if (seen[key].has(value)) failures.push(`${file}: same ${key} as ${seen[key].get(value)}`);
      else seen[key].set(value, file);
    }
  }

  for (const [, json] of html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)) {
    let data;
    try { data = JSON.parse(json); } catch { failures.push(`${file}: JSON-LD does not parse`); continue; }
    JSON.stringify(data, (_, value) => {
      if (value && typeof value === 'object' && !Array.isArray(value)) checkNode(file, value, html);
      return value;
    });
  }

  for (const [, raw] of html.matchAll(/<a\b[^>]*?\shref="([^"]*)"/g)) {
    const href = decode(raw);
    const internal = (href.startsWith('/') && !href.startsWith('//')) || /^https?:\/\/(www\.)?khaledzaky\.com([/?#]|$)/i.test(href);
    if (!internal) continue;
    links++;
    if (canonicalHref(href) !== href) failures.push(`${file}: link is not canonical: ${href}`);
    if (!fileFor(href)) failures.push(`${file}: link target does not exist: ${href}`);
  }
}

if (!personDefined) failures.push('about/index.html does not define the author profile in JSON-LD');

const feed = files.has('rss.xml') ? [...read('rss.xml').matchAll(/<item>[\s\S]*?<link>([^<]+)<\/link>/g)].map((m) => decode(m[1])) : [];
if (!feed.length) failures.push('rss.xml is missing or empty');
for (const url of feed) {
  const page = pages.get(fileFor(url));
  if (!page || page.noindex) failures.push(`rss.xml: item is not a built, indexable page: ${url}`);
}
const llms = files.has('llms.txt') ? [...read('llms.txt').matchAll(/\]\(([^)\s]+)\)/g)].map((m) => m[1]) : [];
if (!llms.length) failures.push('llms.txt is missing or lists no links');
for (const url of llms) {
  if (url === `${SITE}/rss.xml`) continue;
  const page = pages.get(fileFor(url));
  if (canonicalHref(url) !== url || !url.startsWith(`${SITE}/`)) failures.push(`llms.txt: link is not canonical: ${url}`);
  else if (!page || page.noindex) failures.push(`llms.txt: link is not a built, indexable page: ${url}`);
  else if (page.canonical !== url) failures.push(`llms.txt: ${url} has canonical ${page.canonical}`);
}
const postUrl = (u) => /^\/blog\/[^/]+\/$/.test(new URL(u).pathname) && /"@type":"BlogPosting"/.test(pages.get(fileFor(u))?.html || '');
const llmsPosts = new Set(llms.filter((u) => u.startsWith(`${SITE}/blog/`) && postUrl(u)));
for (const url of listed) if (postUrl(url) && !llmsPosts.has(url)) failures.push(`llms.txt is missing a published post: ${url}`);
for (const url of llmsPosts) if (!listed.has(url)) failures.push(`llms.txt lists a post the sitemap does not: ${url}`);

for (const url of [...listed, ...feed, ...llms]) if (/^\/drop(\/|$)/.test(new URL(url, SITE).pathname)) failures.push(`private page is published in the sitemap, feed or llms.txt: ${url}`);

console.log(`check-seo: ${pages.size} pages, ${listed.size} sitemap URLs, ${links} internal links`);
if (failures.length) {
  console.error(`check-seo: FAILED (${failures.length})`);
  for (const f of [...new Set(failures)].slice(0, 50)) console.error(`  ${f}`);
  process.exit(1);
}
console.log('check-seo: OK');
