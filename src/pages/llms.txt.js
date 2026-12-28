import { getCollection } from 'astro:content';
import { llmsTxt } from '../lib/llms.mjs';
import { topics } from '../lib/topics.mjs';

export async function GET() {
  const posts = (await getCollection('blog')).map((post) => ({ slug: post.id, ...post.data }));
  return new Response(llmsTxt({ posts, topics }), { headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}
