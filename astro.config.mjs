import { readdirSync, readFileSync } from 'node:fs';
import { defineConfig } from 'astro/config';
import mdx from '@astrojs/mdx';
import sitemap from '@astrojs/sitemap';
import tailwindcss from '@tailwindcss/vite';
import rehypeLazyImages from './src/plugins/rehype-lazy-images.mjs';
import rehypeStackTables from './src/plugins/rehype-stack-tables.mjs';
import rehypeCanonicalLinks from './src/plugins/rehype-canonical-links.mjs';

// Sitemap lastmod comes only from a post's own `updated` or `date`. A file time or build
// time would mark every page fresh on every deploy, and Google stops trusting that.
const BLOG_DIR = new URL('./src/content/blog/', import.meta.url);
const lastmod = {};
for (const file of readdirSync(BLOG_DIR).filter((f) => /\.mdx?$/.test(f))) {
  const front = readFileSync(new URL(file, BLOG_DIR), 'utf8').match(/^---\r?\n([\s\S]*?)\r?\n---/)?.[1] ?? '';
  const day = (key) => front.match(new RegExp(`^${key}:\\s*["']?(\\d{4}-\\d{2}-\\d{2})`, 'm'))?.[1];
  const value = day('updated') ?? day('date');
  if (value) lastmod[`https://khaledzaky.com/blog/${file.replace(/\.mdx?$/, '')}/`] = value;
}

export default defineConfig({
  site: 'https://khaledzaky.com',
  integrations: [
    mdx(),
    sitemap({
      // /drop is a private upload page: keep it out of the sitemap (check:leaks enforces this).
      filter: (page) => !/^https:\/\/khaledzaky\.com\/drop(\/|$)/.test(page),
      serialize(item) {
        if (lastmod[item.url]) item = { ...item, lastmod: lastmod[item.url] };
        if (item.url === 'https://khaledzaky.com/') {
          return { ...item, priority: 1.0, changefreq: 'weekly' };
        }
        if (item.url.includes('/blog/category/')) {
          return { ...item, priority: 0.4, changefreq: 'weekly' };
        }
        if (item.url.includes('/blog/')) {
          return { ...item, priority: 0.8, changefreq: 'monthly' };
        }
        if (item.url === 'https://khaledzaky.com/blog') {
          return { ...item, priority: 0.9, changefreq: 'daily' };
        }
        return { ...item, priority: 0.6, changefreq: 'monthly' };
      },
    }),
  ],
  vite: {
    plugins: [tailwindcss()],
  },
  output: 'static',
  markdown: {
    rehypePlugins: [rehypeLazyImages, rehypeStackTables, rehypeCanonicalLinks],
    shikiConfig: {
      themes: {
        light: 'github-light',
        dark: 'github-dark',
      },
    },
  },
});
