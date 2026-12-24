/**
 * Up to three posts to read next, chosen from the author's own signals:
 *
 *   - a link between the two posts, in either direction (he connected them himself)
 *   - shared categories, where a rare one says more than one most posts carry
 *
 * A post qualifies with a link, or with two shared categories. Otherwise it gets no
 * suggestion: an empty slot beats a filler one. Ties go to the newer post.
 *
 * @param {import('astro:content').CollectionEntry<'blog'>} post
 * @param {import('astro:content').CollectionEntry<'blog'>[]} posts
 * @returns {import('astro:content').CollectionEntry<'blog'>[]}
 */
export function relatedPosts(post, posts, limit = 3) {
  const live = posts.filter((p) => !p.data.draft);
  /** @type {Record<string, number>} */
  const uses = {};
  for (const p of live) for (const c of p.data.categories) uses[c] = (uses[c] ?? 0) + 1;
  /** @param {import('astro:content').CollectionEntry<'blog'>} from @param {import('astro:content').CollectionEntry<'blog'>} to */
  const linksTo = (from, to) => new RegExp(`/blog/${to.id}(?![a-z0-9-])`).test(from.body ?? '');

  return live
    .filter((p) => p.id !== post.id)
    .map((p) => {
      const linked = linksTo(post, p) || linksTo(p, post);
      const shared = p.data.categories.filter((c) => post.data.categories.includes(c));
      const topic = shared.reduce((sum, c) => sum + Math.log(live.length / uses[c]), 0);
      return { p, linked, shared, score: (linked ? 3 : 0) + topic };
    })
    .filter(({ linked, shared }) => linked || shared.length >= 2)
    .sort((a, b) => b.score - a.score || b.p.data.date.valueOf() - a.p.data.date.valueOf() || a.p.id.localeCompare(b.p.id))
    .slice(0, limit)
    .map(({ p }) => p);
}
