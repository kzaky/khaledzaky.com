/**
 * Runs the CloudFront viewer-request function exactly as written in template.yaml.
 *   node --test infra/tests/viewer-request.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import vm from 'node:vm';

const template = readFileSync(new URL('../template.yaml', import.meta.url), 'utf8');
const block = template.match(/\n  ViewerRequestFunction:[\s\S]*?\n      FunctionCode: \|\n([\s\S]*?)\n\n  ViewerResponseFunction:/)[1];
const code = block.replace(/^ {8}/gm, '');
const context = vm.createContext({});
vm.runInContext(code, context);

/** Parses a query the way CloudFront hands it over: undecoded, repeats in multiValue. */
function parse(query) {
  const out = {};
  for (const part of query ? query.split('&') : []) {
    const at = part.indexOf('=');
    const key = at < 0 ? part : part.slice(0, at);
    const value = at < 0 ? '' : part.slice(at + 1);
    if (out[key]) (out[key].multiValue ??= [{ value: out[key].value }]).push({ value });
    else out[key] = { value };
  }
  return out;
}
function run(url, host = 'khaledzaky.com') {
  const at = url.indexOf('?');
  const uri = at < 0 ? url : url.slice(0, at);
  const event = { request: { method: 'GET', uri, querystring: parse(at < 0 ? '' : url.slice(at + 1)), headers: { host: { value: host } } } };
  const result = context.handler(event);
  return result.statusCode ? { status: result.statusCode, to: result.headers.location.value } : { origin: result.uri };
}
const APEX = 'https://khaledzaky.com';
const redirects = (from, to, host) => test(`${host ?? 'apex'} ${from} -> 301 ${to}`, () => {
  assert.deepEqual(run(from, host), { status: 301, to: APEX + to });
  // One hop: following the redirect must reach the origin, never another redirect.
  assert.ok(run(to).origin, `${to} redirects again`);
});
const serves = (from, origin) => test(`${from} serves ${origin}`, () => assert.deepEqual(run(from), { origin }));

test('fits the 10 KB CloudFront Function limit', () => assert.ok(Buffer.byteLength(code) < 10240));

for (const page of ['/blog', '/about', '/work', '/trust', '/trust/evals', '/blog/agents-are-not-software', '/blog/category/ai']) {
  redirects(page, `${page}/`);
  redirects(page, `${page}/`, 'www.khaledzaky.com');
}
redirects('/topics/ai-governance', '/topics/ai-governance/');

// Categories merged on 2026-12-24. Each old page goes to one that still has posts.
const merged = {
  'agent%20identity': 'identity', delegation: 'identity', 'customer%20experience': 'identity',
  'agent%20reliability': 'ai', 'agentic%20engineering': 'ai', 'agentic-ai': 'ai', 'ai%20evals': 'ai',
  'ai%20governance': 'ai', 'software%20factories': 'ai', tech: 'ai',
  'platform%20engineering': 'platform-engineering', product: 'career',
};
for (const [from, to] of Object.entries(merged)) {
  redirects(`/blog/category/${from}/`, `/blog/category/${to}/`);
  redirects(`/blog/category/${from}`, `/blog/category/${to}/`, 'www.khaledzaky.com');
}
redirects('/blog/category/ai+evals/', '/blog/category/ai/');
redirects('/blog/category/tech/?utm_source=x', '/blog/category/ai/?utm_source=x');
for (const kept of ['ai', 'blockchain', 'career', 'cloud', 'devops', 'identity', 'leadership', 'platform-engineering', 'security', 'constructor']) {
  serves(`/blog/category/${kept}/`, `/blog/category/${kept}/index.html`);
}
redirects('/blog/a?utm_source=linkedin&utm_medium=social&utm_campaign=x&utm_content=y', '/blog/a/?utm_source=linkedin&utm_medium=social&utm_campaign=x&utm_content=y');
redirects('/blog/a?t=1&t=2&q=%20a%26b%3D', '/blog/a/?t=1&t=2&q=%20a%26b%3D');
redirects('/feed.xml', '/rss.xml');
redirects('/feed.xml', '/rss.xml', 'www.khaledzaky.com');
redirects('/', '/', 'www.khaledzaky.com');

// Every legacy post, from the archived Jekyll categories and `permalink: pretty`.
const legacy = {
  '/code/2017/02/20/Digital-Signage-Solution-with-Raspberry-Pi/': 'digital-signage-solution-with-raspberry-pi',
  '/cloud/2017/05/27/What-is-Cloud/': 'what-is-cloud',
  '/blockchain/bitcoin/2017/12/10/What-is-Bitcoin/': 'what-is-bitcoin',
  '/blockchain/bitcoin/ethereum/2017/12/11/Buying-Bitcoin-in-Canada/': 'buying-bitcoin-in-canada',
  '/blockchain/bitcoin/2017/12/11/How-can-I-Get-Bitcoin/': 'how-can-i-get-bitcoin',
  '/blockchain/bitcoin/ethereum/2017/12/17/Top-10-Crytpos/': 'top-10-cryptos',
  '/blockchain/2017/12/19/Understanding-Blockchain/': 'understanding-blockchain',
  '/blockchain/ethereum/2017/12/20/What-is-Ethereum/': 'what-is-ethereum',
  '/blockchain/bitcoin/2017/12/22/Coinbase-Shutting-Down-Bitcoin-Trading-is-it-even-legal/': 'coinbase-shutting-down-bitcoin-trading',
  '/cloud/devops/code/2018/10/31/My-Website-is-now-serverless!/': 'my-website-is-now-serverless',
  '/cloud/devops/code/2018/10/31/My-Website-is-now-serverless%21/': 'my-website-is-now-serverless',
  '/product/career/tech/2019/06/27/Learn-from-a-Real-Product-Manager-at-BrainStation/': 'learn-from-a-real-product-manager-at-brainstation',
  '/cloud/career/aws/leadership/tech/2022/04/25/4-Months-with-Amazon-Web-Services/': '4-months-with-amazon-web-services',
  '/cloud/aws/tech/2022/11/16/You-can-assign-multiple-MFA-devices-in-AWS-IAM/': 'multiple-mfa-devices-in-aws-iam',
  '/identity/security/mfa/2023/01/18/Challenges-with-MFA-Adoption/': 'challenges-with-mfa-adoption',
};
for (const [from, slug] of Object.entries(legacy)) {
  redirects(from, `/blog/${slug}/`);
  redirects(from.slice(0, -1), `/blog/${slug}/`, 'www.khaledzaky.com');
  test(`${slug} is a published post`, () => assert.ok(existsSync(new URL(`../../src/content/blog/${slug}.md`, import.meta.url))));
}

// Unchanged behaviour: /drop is never redirected, files keep their path, unknown paths reach the 404.
serves('/', '/index.html');
serves('/blog/', '/blog/index.html');
serves('/blog/a/', '/blog/a/index.html');
serves('/drop', '/drop/index.html');
serves('/drop/', '/drop/index.html');
serves('/robots.txt', '/robots.txt');
serves('/sitemap-index.xml', '/sitemap-index.xml');
serves('/rss.xml', '/rss.xml');
serves('/trust/handout.pdf', '/trust/handout.pdf');
serves('/_astro/x.css', '/_astro/x.css');
serves('/nope-xyz', '/nope-xyz/index.html');
serves('/code/2016/12/31/so-you-want-to-start-vaping/', '/code/2016/12/31/so-you-want-to-start-vaping/index.html');
serves('/a/2017/01/01/constructor/', '/a/2017/01/01/constructor/index.html');
serves('//evil.example/x', '//evil.example/x');
test('www //evil.example stays on the site', () => assert.match(run('//evil.example/x', 'www.khaledzaky.com').to, /^https:\/\/khaledzaky\.com\//));
