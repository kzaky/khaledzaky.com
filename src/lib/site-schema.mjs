/**
 * One author, one id. Every page that names Khaled in JSON-LD uses this object, so a
 * parser sees the same person on a post, the blog index and the About page, which holds
 * the full profile. Keep it to what the site itself shows a reader.
 */
export const SITE_URL = 'https://khaledzaky.com';
export const PERSON_ID = `${SITE_URL}/about/#person`;
export const WEBSITE_ID = `${SITE_URL}/#website`;
export const BLOG_ID = `${SITE_URL}/blog/#blog`;

/** Shown under every post's byline, in the footer and in the feed. */
export const DISCLAIMER = "Personal blog. Views are my own, not my employer's.";

export const PERSON = {
  '@type': 'Person',
  '@id': PERSON_ID,
  name: 'Khaled Zaky',
  url: `${SITE_URL}/about/`,
};

/** A post's author: the shared person for Khaled, a bare name for anyone else. */
export const authorFor = (name) => (name === PERSON.name ? PERSON : { '@type': 'Person', name });
