/**
 * The site's public URL contract: https apex host, trailing slash on every page.
 * Canonical tags and the sitemap already say so; this makes internal links agree.
 *
 * Returns page links to this site with the slash added (query and fragment kept),
 * and every other href unchanged: external links, files (a dot in the last path
 * segment), fragments, and the private /drop page.
 */
const SITE = /^https?:\/\/(?:www\.)?khaledzaky\.com(?=[/?#]|$)/i;

export function canonicalHref(href) {
  if (typeof href !== 'string') return href;
  const host = href.match(SITE)?.[0] ?? '';
  const rest = href.slice(host.length);
  if (!host && (!rest.startsWith('/') || rest.startsWith('//'))) return href;
  const [, path, tail] = rest.match(/^([^?#]*)(.*)$/s);
  if (path === '/drop' || path.startsWith('/drop/')) return href;
  const origin = host && 'https://khaledzaky.com';
  if (path.endsWith('/') || path.split('/').pop().includes('.')) return origin + path + tail;
  return `${origin}${path}/${tail}`;
}
