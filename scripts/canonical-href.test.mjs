import test from 'node:test';
import assert from 'node:assert/strict';
import { canonicalHref } from '../src/lib/canonical-href.mjs';

const cases = [
  // page links gain the slash; query (repeats, encoding) and fragment survive as written
  ['/blog', '/blog/'],
  ['/blog/a-post', '/blog/a-post/'],
  ['/blog/a-post?a=1&a=2&x=%20y%26z#part', '/blog/a-post/?a=1&a=2&x=%20y%26z#part'],
  ['/blog/category/ai%20governance', '/blog/category/ai%20governance/'],
  ['https://khaledzaky.com/blog/a-post', 'https://khaledzaky.com/blog/a-post/'],
  ['http://www.khaledzaky.com/about', 'https://khaledzaky.com/about/'],
  ['https://khaledzaky.com', 'https://khaledzaky.com/'],
  // everything else is untouched
  ['/', '/'],
  ['/blog/a-post/', '/blog/a-post/'],
  ['/rss.xml', '/rss.xml'],
  ['/trust/handout.pdf', '/trust/handout.pdf'],
  ['/drop', '/drop'],
  ['#part', '#part'],
  ['//evil.example/path', '//evil.example/path'],
  ['https://khaledzaky.com.evil.example/a', 'https://khaledzaky.com.evil.example/a'],
  ['https://example.com/a', 'https://example.com/a'],
  ['mailto:someone@example.com', 'mailto:someone@example.com'],
  [undefined, undefined],
];
for (const [input, want] of cases) {
  test(`canonicalHref(${input})`, () => {
    assert.equal(canonicalHref(input), want);
    assert.equal(canonicalHref(want), want, 'idempotent');
  });
}
