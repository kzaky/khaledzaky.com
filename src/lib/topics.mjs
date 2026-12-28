/**
 * Curated reading paths, served at /topics/<slug>/. They sit beside the category pages,
 * which list every post carrying a tag; these pick a few and say why, in reading order.
 *
 * Each `why` states what that post argues or found, so check it against the post before
 * changing it. scripts/topics.test.mjs fails if a listed post is missing or a draft.
 */
export const topics = [
  {
    slug: 'ai-agent-evaluation',
    title: 'AI agent evaluation and reliability',
    short: 'What a passing score proves, when a model can judge a model, and how to test the tests.',
    description: 'Essays on evaluating AI agents: testing the eval suite itself, choosing LLM judges, and turning scores into decisions.',
    intro: [
      'An eval suite that passes every night tells you the suite passed. It doesn\'t tell you the suite would catch a bug. That gap is what these essays are about: whether the checks work, whether the judge is independent, and who acts on the score.',
      'Start with the experiment, then work back to the design questions behind it.',
    ],
    posts: [
      { slug: 'your-eval-suite-passes-every-night-have-you-ever-tested-whether-it-catches-a-bug', why: 'Six known faults planted in a published post. The rules and judges caught three for the right reason, and blocked the clean post too.' },
      { slug: 'your-llm-judge-should-earn-the-first-call', why: 'How to qualify each decision, then start with the least expensive check that clears the bar.' },
      { slug: 'your-judge-is-not-an-independent-reviewer', why: 'Why a model reviewing its own work has a structural bias that a better prompt won\'t remove.' },
      { slug: 'the-model-didnt-change-the-decision-did', why: 'What it means for your old evals when changing only how a question is asked moves a model\'s accuracy.' },
      { slug: 'everyone-is-building-evaluators-almost-nobody-is-building-decision-engines', why: 'The layer that turns evaluation evidence into a governed action, and why it starts as an org design problem.' },
      { slug: 'building-an-automated-model-evaluation-pipeline-what-worked-what-didnt', why: 'A prototype that set out to cut model certification from weeks to hours, including what didn\'t work.' },
    ],
  },
  {
    slug: 'agent-identity',
    title: 'Agent identity and delegated authority',
    short: 'Who an agent is, what it may do, on whose behalf, and how you take that back.',
    description: 'Essays on AI agent identity: authentication, delegation, permission scope and expiry, and why knowing who an agent is does not settle what it may do.',
    intro: [
      'Authentication answers one question: is this the agent it claims to be? It doesn\'t say who sent it, what it may do for them, or when that permission ends. Those are delegation questions, and they get harder every time one agent calls another.',
      'The first two essays set out the problem. The rest test it on banks, airlines and a $75 payment.',
    ],
    posts: [
      { slug: 'the-agent-has-an-identity-who-gave-it-authority', why: 'Three questions every agent action has to answer: who is it, may it, and why. The first is becoming infrastructure. The last can\'t be outsourced.' },
      { slug: 'delegation-is-the-real-identity-problem-in-agentic-ai', why: 'What happens to authority and intent when agents call agents, and where OAuth token exchange stops helping.' },
      { slug: 'the-agent-is-traveling-on-your-passport', why: 'Why banks block agents that sign in with a customer\'s password, and what is still missing.' },
      { slug: 'both-grants-passed-at-hour-six-only-one-still-works', why: 'One $75 request, two expiry times, and a scorer that passed both.' },
      { slug: 'the-agent-stayed-in-scope-my-definition-of-scope-didnt', why: 'A test of the step that turns a sentence into an agent\'s permitted scope.' },
      { slug: 'your-customer-sent-an-agent-your-website-called-it-a-bot', why: 'Better questions than "is it a bot?" when a customer\'s agent shows up at your site.' },
    ],
  },
  {
    slug: 'ai-governance',
    title: 'AI governance and agent control planes',
    short: 'What has to happen after a check fails, and how to run a fleet of agents instead of one.',
    description: 'Essays on AI governance as a platform problem: agent control planes, runtime contracts, governance debt, and proving you can stop an agent.',
    intro: [
      'A score is not a control, and an alert is not accountability. Governance starts where the evaluation ends: something has to decide what happens next, record it, and be able to stop the agent.',
      'These essays go from the difference between tooling and governance to the harder operating questions, such as coverage, drift and shutdown.',
    ],
    posts: [
      { slug: 'the-evaluation-stack-is-not-the-governance-platform', why: 'Gives the eval tooling its due, then shows what it leaves undecided.' },
      { slug: 'the-missing-runtime-contract-between-ai-evals-and-ai-governance', why: 'When an output fails validation, the platform has to know what happens next. Most teams haven\'t written that down.' },
      { slug: 'from-guardrails-to-operating-model-the-agent-control-plane', why: 'Every plane has brakes, but the airport still needs a tower. The case for a fleet-level control plane.' },
      { slug: 'your-agent-control-plane-has-a-coverage-problem', why: 'A control plane governs the paths it sees. This one is about the paths it doesn\'t.' },
      { slug: 'where-ai-governance-debt-accumulates-the-agent-lifecycle', why: 'Why the first agent is over-governed and the tenth is where the debt starts.' },
      { slug: 'the-halt-you-never-tested', why: 'Telling an agent to stop is another prompt. Stopping it means closing every path it could act through, and proving it.' },
    ],
  },
  {
    slug: 'ai-engineering',
    title: 'AI engineering in production',
    short: 'What broke, what it cost, and what changed in the agent systems I run myself.',
    description: 'Field notes on running AI agents in production: silent failures, real costs, observability, and where to spend a verification budget.',
    intro: [
      'I run agents for this blog and for my wife\'s design studio, and they fail in ways the design documents didn\'t predict. These posts are the field notes, with the logs and bills where I have them.',
      'The first four are about specific systems. The last two are the general lessons about seeing what agents do and deciding what is worth checking.',
    ],
    posts: [
      { slug: 'ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed', why: 'A booking fix passed every check and was never switched on. The third kind of done is true in production.' },
      { slug: 'my-blogging-agent-rejects-its-own-drafts', why: 'Ten months of logs and billing, used to correct what I had published about cost and quality.' },
      { slug: 'practicing-what-i-preach-what-i-added-and-skipped-when-auditing-my-own-blogging-agent', why: 'I audited my blogging agent against the eval and guardrail practices I write about. I added two light checks and skipped golden datasets, A/B prompt tests and outside eval platforms on purpose.' },
      { slug: 'the-silent-failure-mode-in-multi-pass-llm-pipelines-when-your-model-runs-out-of-tokens-and-says-nothing', why: 'Two audit passes were skipped for months, and the fallback logic made it look like success.' },
      { slug: 'agent-observability-the-missing-layer-in-agentic-ai-platforms', why: 'Why debugging and auditing agents needs a record of the whole trajectory, not just the output.' },
      { slug: 'verification-is-a-budget-not-a-default', why: 'Checking everything with an LLM costs tokens and time. How to spend that effort where the risk is.' },
    ],
  },
];

export const topicsFor = (postSlug) => topics.filter((t) => t.posts.some((p) => p.slug === postSlug));
