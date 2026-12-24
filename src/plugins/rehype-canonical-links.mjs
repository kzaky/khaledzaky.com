import { visit } from 'unist-util-visit';
import { canonicalHref } from '../lib/canonical-href.mjs';

/** Points links between posts at the canonical (trailing slash) URL, whatever the Markdown says. */
export default function rehypeCanonicalLinks() {
  return (tree) => {
    visit(tree, 'element', (node) => {
      if (node.tagName === 'a' && node.properties?.href) {
        node.properties.href = canonicalHref(node.properties.href);
      }
    });
  };
}
