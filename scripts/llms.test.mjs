import { test } from 'node:test';
import assert from 'node:assert/strict';
import { llmsTxt } from '../src/lib/llms.mjs';

const posts = [
  { slug: 'older', title: 'Older post', description: 'First line\nsecond line', date: new Date('2026-01-01') },
  { slug: 'newer', title: 'Newer post', description: 'Newest.', date: new Date('2026-06-01') },
  { slug: 'secret-draft', title: 'Draft', description: 'Not yet.', date: new Date('2026-07-01'), draft: true },
  { slug: 'drop', title: 'Drop', date: new Date('2026-07-02') },
  { slug: 'no-summary', title: 'No summary', date: new Date('2025-01-01') },
];
const topics = [{ slug: 'ai-engineering', title: 'AI engineering', short: 'Shipping AI.' }];
const out = llmsTxt({ posts, topics });

test('starts with the title and summary the llms.txt proposal expects', () => {
  assert.match(out, /^# Khaled Zaky\n\n> /);
  assert.match(out, /Experimental/);
});

test('lists published posts newest first with their own summary on one line', () => {
  const lines = out.split('\n');
  const newer = lines.indexOf('- [Newer post](https://khaledzaky.com/blog/newer/): Newest.');
  const older = lines.indexOf('- [Older post](https://khaledzaky.com/blog/older/): First line second line');
  assert.ok(newer > 0 && older > newer, out);
  assert.ok(lines.includes('- [No summary](https://khaledzaky.com/blog/no-summary/)'), 'a missing description leaves no dangling colon');
});

test('never lists drafts or private routes', () => {
  assert.doesNotMatch(out, /secret-draft|Not yet|\/drop/);
});

test('links topics with canonical trailing-slash URLs', () => {
  assert.ok(out.includes('- [AI engineering](https://khaledzaky.com/topics/ai-engineering/): Shipping AI.'));
  for (const [, url] of out.matchAll(/\]\(([^)]+)\)/g)) {
    assert.match(url, /^https:\/\/khaledzaky\.com\/(.*\/|rss\.xml)?$/, url);
  }
});

test('has no en or em dashes', () => {
  assert.doesNotMatch(out, /[\u2013\u2014]/);
});
