#!/usr/bin/env node
/**
 * Canonical-URL gate, run after `npm run build` in CI. Exits 1 when dist/ breaks the
 * public URL contract (https apex, trailing slash, one URL per page):
 *
 *   sitemap   every <loc> is unique, canonical, built, indexable and self-canonical;
 *             every indexable canonical page is listed; lastmod is a real, past date
 *   robots    robots.txt names the sitemap index and that index names a built child
 *   metadata  og:url and JSON-LD page URLs use the canonical form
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

// Dead links in published posts that wait for the author to choose the right target.
// Printed on every run; delete the entry when the post is fixed.
const AWAITING_AUTHOR = new Set([
  `${SITE}/blog/from-governance-is-a-platform-problem-to-governance-is-infrastructure/`,
]);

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

let links = 0;
for (const [file, { html, canonical, noindex }] of pages) {
  if (!noindex && !listed.has(canonical)) failures.push(`${file}: indexable page is missing from the sitemap`);
  const og = html.match(/<meta property="og:url" content="([^"]+)"/)?.[1];
  if (og && decode(og) !== canonical) failures.push(`${file}: og:url ${og} differs from canonical ${canonical}`);

  for (const [, json] of html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)) {
    let data;
    try { data = JSON.parse(json); } catch { failures.push(`${file}: JSON-LD does not parse`); continue; }
    JSON.stringify(data, (key, value) => {
      if (['url', 'item', '@id'].includes(key) && typeof value === 'string' && value !== SITE && canonicalHref(value) !== value) {
        failures.push(`${file}: JSON-LD ${key} is not canonical: ${value}`);
      }
      return value;
    });
  }

  for (const [, raw] of html.matchAll(/<a\b[^>]*?\shref="([^"]*)"/g)) {
    const href = decode(raw);
    const internal = (href.startsWith('/') && !href.startsWith('//')) || /^https?:\/\/(www\.)?khaledzaky\.com([/?#]|$)/i.test(href);
    if (!internal) continue;
    links++;
    if (canonicalHref(href) !== href) failures.push(`${file}: link is not canonical: ${href}`);
    if (!fileFor(href)) {
      if (AWAITING_AUTHOR.has(href)) console.log(`check-seo: known dead link, needs the author: ${file} -> ${href}`);
      else failures.push(`${file}: link target does not exist: ${href}`);
    }
  }
}

console.log(`check-seo: ${pages.size} pages, ${listed.size} sitemap URLs, ${links} internal links`);
if (failures.length) {
  console.error(`check-seo: FAILED (${failures.length})`);
  for (const f of [...new Set(failures)].slice(0, 50)) console.error(`  ${f}`);
  process.exit(1);
}
console.log('check-seo: OK');
