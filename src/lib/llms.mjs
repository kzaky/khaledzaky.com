/**
 * /llms.txt, an experimental pilot of the llms.txt proposal (https://llmstxt.org/).
 * It is a short index for assistants that read it: canonical URLs and the summaries the
 * pages already show. It is not a Google ranking or AI-inclusion requirement; indexable HTML,
 * the sitemap and robots.txt stay what search engines use.
 *
 * Built from the same content collection and curated topics as the site, so it never needs
 * hand upkeep. Drafts and private routes (/drop) never appear. check-seo checks every link.
 */
import { SITE_URL } from './site-schema.mjs';

const line = (s) => String(s || '').replace(/\s+/g, ' ').trim();
const item = (title, url, note) => `- [${line(title)}](${url})${line(note) ? `: ${line(note)}` : ''}`;

/**
 * @param {{ posts: {slug: string, title: string, description?: string, date: Date, draft?: boolean}[],
 *           topics: {slug: string, title: string, short: string}[] }} input
 */
export function llmsTxt({ posts, topics }) {
  const published = posts
    .filter((p) => !p.draft && !/^drop(\/|$)/.test(p.slug))
    .sort((a, b) => b.date.valueOf() - a.date.valueOf());
  return [
    '# Khaled Zaky',
    '',
    '> Personal blog of Khaled Zaky on agentic AI, AI evaluation and governance, agent identity, platform engineering and cloud. Views are his own, not his employer\'s.',
    '',
    'Experimental: this file is a pilot of the llms.txt proposal, generated at build time from the published posts. Each link is the canonical page; the HTML pages are the source of record.',
    '',
    '## About',
    '',
    item('About Khaled Zaky', `${SITE_URL}/about/`, 'Author background and contact'),
    item('All posts', `${SITE_URL}/blog/`, 'Every published post, newest first'),
    item('RSS feed', `${SITE_URL}/rss.xml`),
    '',
    '## Topics',
    '',
    ...topics.map((t) => item(t.title, `${SITE_URL}/topics/${t.slug}/`, t.short)),
    '',
    '## Posts',
    '',
    ...published.map((p) => item(p.title, `${SITE_URL}/blog/${p.slug}/`, p.description)),
    '',
  ].join('\n');
}
