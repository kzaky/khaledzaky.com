Most teams give their first production agent the same credential they give a batch job: a long-lived API key stored in a secrets manager. It works on the first day, and that is the trouble. The key outlives the task it was issued for, it carries every permission the job might ever need, and nobody notices when it is copied into a log or a prompt.

An agent is not a batch job. A batch job runs the same code path every night, so its permissions can be reviewed once and trusted. An agent chooses its own path at run time. The same agent that summarises a ticket today may decide tomorrow that the fastest way to close it is to change a customer's email address. The permissions it holds have to cover the worst path it could take, not the path it usually takes.

Short-lived credentials change that calculation. When an agent receives a token scoped to one task and valid for a few minutes, a leaked token is worth very little. It expires before most attackers could use it, and it only opens the doors that one task needed. The question an auditor asks also gets easier to answer. Instead of asking what the agent could have done with a key that has existed for a year, they can ask what this token allowed during the ten minutes it was alive.

There is a cost. Something has to issue those tokens, and that issuer becomes part of the critical path. If it is slow, every agent action is slow. If it is down, every agent stops. Teams that already run a workload identity system for their services can usually extend it to agents with modest effort. Teams that do not will be building one, and they should plan for that work rather than discover it halfway through a pilot.

The pattern also exposes a design question that long-lived keys hide. To scope a token to a task, someone has to define what the task is allowed to touch. That definition is the real control. The token is only the mechanism that enforces it, and an agent with a well-scoped token and a vague task definition is no safer than one with a static key.

None of this is new to identity engineers. What is new is how quickly agents make the old shortcuts expensive.
