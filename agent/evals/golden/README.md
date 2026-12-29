# Golden topics

A fixed set of inputs for regression-testing the LLM side of the pipeline. The other evals
in `agent/evals/` replay the author's hand fixes against the deterministic gate; they can't
tell you whether a new draft model, prompt or judge order writes worse posts. These topics
can: run each one through Research, Draft, Verify and Evaluate before and after a change,
and compare the gate findings, rubric scores and verify verdicts side by side.

Nothing runs these automatically yet. Each run calls Bedrock and the search APIs.

## Format

`topics.json` is a list of:

| Field | Meaning |
|---|---|
| `id` | Stable key for comparing runs |
| `topic` | What the ingest email's subject would be |
| `categories` | Site categories, as the `Categories:` directive would set them |
| `author_content` | The email body: terse bullets in the author's note-taking style. Lines starting with `Goal:`, `Tone:`, `Avoid:` or `Analogies:` are directives that `ingest` strips into their own fields |
| `exercises` | What the topic is there to stress, so a regression can be traced to the right stage |

## How the topics were picked

- **Subjects** follow what the author publishes: agent identity and delegation, evaluation
  and judges, governance and human review, platform engineering, and cloud identity from his
  AWS Identity and FIDO Alliance work. None reuses an existing post title.
- **Shapes** cover each code path at least once: a comparison (comparison diagram and table),
  a staged progression (progression diagram), a statistics-heavy topic where every figure
  must come from a primary source (bar chart, citation verify, the precision-claim check),
  an argument with no charts at all, a personal build log (first person, code blocks,
  measured before and after), a layered topic (stack diagram) and an identity rollout topic
  that leans on his own experience.
- **Traps** are deliberate. The breach-numbers topic tells the pipeline to drop an unsourced
  statistic, so a draft that keeps one is a fact-check regression. The human-review topic's
  notes contain an antithesis ("aren't oversight, they're a liability shield"); the draft
  should use the point without turning the whole post into that cadence. The passkeys notes use
  Canadian forms (organizations, enrolment) to catch spelling drift.

Keep the set small and stable. Add a topic when a regression gets through that none of
these would have caught, and don't edit an existing one: change its `id` instead, so old
runs stay comparable.
