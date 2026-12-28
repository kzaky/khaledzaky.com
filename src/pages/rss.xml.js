import rss from '@astrojs/rss';
import { getCollection } from 'astro:content';
import sanitizeHtml from 'sanitize-html';
import MarkdownIt from 'markdown-it';
import { canonicalHref } from '../lib/canonical-href.mjs';
import { DISCLAIMER } from '../lib/site-schema.mjs';

const parser = new MarkdownIt();

export async function GET(context) {
  const posts = (await getCollection('blog'))
    .filter((post) => !post.data.draft)
    .sort((a, b) => b.data.date.valueOf() - a.data.date.valueOf());

  return rss({
    title: 'Khaled Zaky',
    description: "Khaled Zaky's blog on agentic AI, platform engineering, cloud architecture, identity, and building real systems that ship.",
    site: context.site,
    items: posts.map((post) => ({
      title: post.data.title,
      pubDate: post.data.date,
      description: post.data.description || '',
      link: `/blog/${post.id}/`,
      categories: post.data.categories,
      content: `<p><em>${DISCLAIMER}</em></p>\n` + sanitizeHtml(parser.render(post.body || ''), {
        allowedTags: sanitizeHtml.defaults.allowedTags.concat(['img']),
        // Feed readers have no base URL, so links between posts must be absolute.
        transformTags: {
          a: (tagName, attribs) => {
            const href = canonicalHref(attribs.href);
            return {
              tagName,
              attribs: href ? { ...attribs, href: href.startsWith('/') && !href.startsWith('//') ? `https://khaledzaky.com${href}` : href } : attribs,
            };
          },
        },
      }),
    })),
    customData: '<language>en-us</language>',
  });
}
