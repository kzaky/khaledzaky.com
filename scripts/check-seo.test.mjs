/**
 * Proves check-seo catches what it claims to: a small valid site passes, and each
 * deliberate break fails with its own message.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT = fileURLToPath(new URL('./check-seo.mjs', import.meta.url));
const S = 'https://khaledzaky.com';
const person = { '@type': 'Person', '@id': `${S}/about/#person`, name: 'Khaled Zaky', url: `${S}/about/` };

const page = (path, title, ld, body = '') => `<html><head><link rel="canonical" href="${S}${path}"><title>${title}</title>
<meta name="description" content="About ${title}"><meta property="og:url" content="${S}${path}">
<script type="application/ld+json">${JSON.stringify(ld)}</script></head><body><h1>${title}</h1>${body}</body></html>`;

const post = {
  '@type': 'BlogPosting', headline: 'A post', author: person, url: `${S}/blog/a/`, image: `${S}/og/a.jpg`,
  datePublished: '2026-01-02T00:00:00.000Z', dateModified: '2026-01-03T00:00:00.000Z',
  mainEntityOfPage: { '@type': 'WebPage', '@id': `${S}/blog/a/` },
};
const POST_DATE = '<time datetime="2026-01-02">January 2, 2026</time>';
const urls = (list) => `<urlset>${list.map((u) => `<url><loc>${S}${u}</loc></url>`).join('')}</urlset>`;
const site = () => ({
  'index.html': page('/', 'Home', { '@type': 'WebSite', '@id': `${S}/#website`, author: person }, '<a href="/blog/a/">A</a>'),
  'about/index.html': page('/about/', 'About', { '@type': 'ProfilePage', mainEntity: { ...person, jobTitle: 'Engineer' } }),
  'blog/a/index.html': page('/blog/a/', 'A post', post, POST_DATE),
  'og/a.jpg': 'x',
  'robots.txt': `User-agent: *\nSitemap: ${S}/sitemap-index.xml\n`,
  'sitemap-index.xml': `<sitemapindex><loc>${S}/sitemap-0.xml</loc></sitemapindex>`,
  'sitemap-0.xml': urls(['/', '/about/', '/blog/a/']),
  'rss.xml': `<rss><channel><link>${S}</link><item><title>A</title><link>${S}/blog/a/</link></item></channel></rss>`,
  'llms.txt': `# Khaled Zaky\n\n- [About](${S}/about/)\n- [RSS](${S}/rss.xml)\n- [A post](${S}/blog/a/): About A\n`,
});

function run(change = () => {}) {
  const files = site();
  change(files);
  const dir = mkdtempSync(join(tmpdir(), 'check-seo-'));
  try {
    for (const [name, content] of Object.entries(files)) {
      mkdirSync(dirname(join(dir, name)), { recursive: true });
      writeFileSync(join(dir, name), content);
    }
    const { status, stdout, stderr } = spawnSync(process.execPath, [SCRIPT, dir], { encoding: 'utf8' });
    return { status, out: stdout + stderr };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
const withPost = (patch) => (f) => { f['blog/a/index.html'] = page('/blog/a/', 'A post', { ...post, ...patch }, POST_DATE); };

test('a valid site passes', () => {
  const { status, out } = run();
  assert.equal(status, 0, out);
});

const breaks = {
  'empty description': [(f) => { f['index.html'] = f['index.html'].replace('About Home', ''); }, /description is empty/],
  'missing title': [(f) => { f['index.html'] = f['index.html'].replace(/<title>.*?<\/title>/, ''); }, /title is empty/],
  'duplicate description': [(f) => { f['index.html'] = f['index.html'].replace('About Home', 'About About'); }, /same description as/],
  'second author id': [withPost({ author: { ...person, '@id': `${S}/#khaled` } }), /expected https:\/\/khaledzaky\.com\/about\/#person/],
  'author without an id': [withPost({ author: { '@type': 'Person', name: 'Khaled Zaky' } }), /has @id undefined/],
  'schema link to a missing page': [withPost({ isPartOf: { '@id': `${S}/nope/#blog` } }), /@id does not resolve/],
  'schema image that was not built': [withPost({ image: `${S}/og/b.jpg` }), /image does not resolve/],
  'schema link without the slash': [withPost({ url: `${S}/blog/a` }), /url is not canonical/],
  'headline that is not the h1': [withPost({ headline: 'Another post' }), /headline differs/],
  'modified before published': [withPost({ dateModified: '2025-01-01T00:00:00.000Z' }), /out of order/],
  'shown date a day off': [(f) => { f['blog/a/index.html'] = f['blog/a/index.html'].replace('January 2', 'January 1'); }, /date shown differs/],
  'missing date': [withPost({ datePublished: undefined }), /dates are missing/],
  'no author profile on About': [(f) => { f['about/index.html'] = page('/about/', 'About', {}); }, /does not define the author profile/],
  'draft left in the feed': [(f) => { f['rss.xml'] = f['rss.xml'].replace('/blog/a/', '/blog/draft/'); }, /item is not a built/],
  'private page in the sitemap': [(f) => { f['sitemap-0.xml'] = urls(['/', '/about/', '/blog/a/', '/drop/']); }, /private page is published/],
  'no llms.txt': [(f) => { delete f['llms.txt']; }, /llms\.txt is missing/],
  'llms.txt missing a post': [(f) => { f['llms.txt'] = f['llms.txt'].replace(/.*blog\/a.*\n/, ''); }, /missing a published post/],
  'llms.txt lists a draft': [(f) => { f['llms.txt'] += `- [D](${S}/blog/draft/)\n`; }, /not a built, indexable page/],
  'llms.txt link without the slash': [(f) => { f['llms.txt'] = f['llms.txt'].replace('/about/', '/about'); }, /link is not canonical/],
  'llms.txt lists /drop': [(f) => { f['llms.txt'] += `- [P](${S}/drop/)\n`; }, /private page is published/],
  'broken internal link': [(f) => { f['index.html'] = f['index.html'].replace('/blog/a/', '/blog/gone/'); }, /link target does not exist/],
};
for (const [name, [change, message]] of Object.entries(breaks)) {
  test(`fails on: ${name}`, () => {
    const { status, out } = run(change);
    assert.equal(status, 1, out);
    assert.match(out, message);
  });
}
