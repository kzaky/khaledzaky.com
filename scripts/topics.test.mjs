import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { topics, topicsFor } from '../src/lib/topics.mjs';

const file = (slug) => new URL(`../src/content/blog/${slug}.md`, import.meta.url);

test('every topic lists 3 to 6 published posts, once each, with a reason', () => {
  for (const topic of topics) {
    const slugs = topic.posts.map((p) => p.slug);
    assert.ok(slugs.length >= 3 && slugs.length <= 6, `${topic.slug} lists ${slugs.length}`);
    assert.equal(new Set(slugs).size, slugs.length, `${topic.slug} repeats a post`);
    for (const { slug, why } of topic.posts) {
      assert.ok(existsSync(file(slug)), `${topic.slug} lists a missing post: ${slug}`);
      assert.doesNotMatch(readFileSync(file(slug), 'utf8').split(/^---$/m)[1], /^draft:\s*true/m, `${slug} is a draft`);
      assert.ok(why.length > 30, `${slug} has no reason to be here`);
    }
  }
});

test('topic copy follows the house rules', () => {
  assert.equal(new Set(topics.map((t) => t.slug)).size, topics.length);
  for (const topic of topics) {
    assert.match(topic.slug, /^[a-z0-9-]+$/);
    assert.doesNotMatch(JSON.stringify(topic), /[\u2013\u2014]/, `${topic.slug} has an en or em dash`);
  }
});

test('topicsFor finds the paths a post belongs to', () => {
  assert.deepEqual(topicsFor('the-halt-you-never-tested').map((t) => t.slug), ['ai-governance']);
  assert.deepEqual(topicsFor('what-is-cloud'), []);
});
