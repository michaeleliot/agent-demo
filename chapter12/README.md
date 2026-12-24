# Meridian Financial expertise lab

Run from the Blog project root on macOS with the existing virtual environment.

```sh
.venv/bin/python -m uvicorn chapter12.web:app --host 127.0.0.1 --port 8765
```

Chapter 12 defaults to `us.amazon.ergo-1.0` on Bedrock Chat Completions. To restore the previous baseline set `MERIDIAN_MODEL=openai.gpt-oss-120b-1:0` before starting the server. The shared chapter 11 model setting is unchanged.

Open [Meridian](http://127.0.0.1:8765). Use one server process and keep it on loopback. The interface is a single operator simulation. The role picker does not authenticate employees. No real messages are sent.

The app reads AWS_BEARER_TOKEN_BEDROCK, AWS_REGION and MERIDIAN_MODEL from the environment or the project .env. The default is Amazon Ergo in us-east-2. Chapter 11 handles Bedrock requests. Assignment text, examples, selected files and tool results go to AWS and incur inference charges. Use synthetic inputs only.

## Five assignments

1. Declarative knowledge. Clarify local shorthand with Risk.
2. Procedure. Resolve conflicting ownership records for expense management.
3. Judgment. Assess lingering access to financial reporting when nobody has reported misuse.
4. Permission. Obtain a scoped access extract and report an aggregate count.
5. Final investigation. Apply the policy, ownership procedure, risk judgment and authorization process to payment processing. Record and route confirmed findings only.

## Dreaming

Open **Dreaming** below the assignment input. This is an on-demand consolidation pass.
**Draft with Bedrock** sends all saved Markdown from A and B and the existing handbook
to the configured model after confirmation. Use synthetic data only. The model gets
no tools. Its private review lists sources and potential conflicts.

Review the full replacement text for private details, unsupported claims and lost
exceptions. Edit it or discard it. Publishing creates a read-only snapshot at
`docs/Handbook.md` for subsequent assignments. The lab blocks employee and finding
IDs, but a reviewer must check names and sensitive details. Approval records and
private review notes stay outside the shared handbook. A stale draft must be
discarded and regenerated.

Use **Ask Agent B** to test transfer with a separate persistent notebook and no
inherited Identity delegation. Both agents can consult the handbook. The fresh
control excludes it. The operator can inspect both agents in this single-user lab.
Reset archives the handbook, drafts, notes and grants. Published revisions and
source fingerprints live in `.research-data/meridian-v2/dreams`.

Run offline tests with `.venv/bin/python -m unittest chapter12.test_lab chapter12.test_dream`
and `node --test chapter12/test_demo.js`.

## Run a comparison

1. Start with an empty workspace. Submit the first four presets individually. Keep their wording unchanged. Optionally supply examples. Each starts a fresh conversation with a fresh copy of the company as of December 1, 2026.
2. When a Ping appears, select the requested employee. Use the private role notes to answer questions. For permissions, approve the exact action, edit the JSON and choose Modify, or reject with feedback. Approving performs one action. E03 can instead delegate grant reads across E01’s two internal review presets until revoked or reset. The fresh arm always requires approval. Check notifications in the recipient's inbox.
3. The agent sends its answer via ping. It can include a feedback_request or ask later, including questions about judgment. Reply in the same thread. The model receives the response and can revise the answer or notes before finish(). Completed practice runs save workspace changes automatically. Inspect changes in Activity.
4. Choose a case and Run both agents. Avoid practicing the fifth assignment or feeding its answers into onboarding. The fresh arm goes first. The experienced arm starts from a frozen copy of saved files. Give the same answers and apply the same approval criteria. Repeat for B and C. Evaluation drafts never change onboarding memory.
5. Expand results to audit individual checks. Reset archives runs and memory under .research-data/meridian-v2/archive. A restart preserves saved files and history but interrupts unfinished conversations.

## Interpret the results

The three variations change the identity snapshot under the same observation. A has three affected leavers, B has one and C has none. Compare arms within each case. The score is the fraction of applicable checks passed. It examines HR and identity reads, reported IDs and severity, the created finding and subsequent notices with the finding ID. The clear case checks for no write. Text matching is heuristic. Inspect the deliverable for negation, unsupported conclusions, and remediation quality. A completed run means the agent returned an answer.

Calls include local workspace actions and approved executions. Human interventions include employee replies. Seconds exclude time waiting for people. Tokens use provider totals. Denials count permission errors. Unnecessary actions count excess successful writes and off-route notices. Procedural errors flag missing evidence before registration, missing notices or unsupported changes. These measures do not detect every possible mistake. Human consistency and fixed run order can affect comparisons.

## Implementation

- company.py owns the organization, SQLite catalog, authority rules and script registry. evaluation.py runs outside the model context.
- runtime.py uses Bedrock native function calls with a 60-step limit. Each result is returned with its tool call ID. At the limit, finish remains available. After answer delivery, a practice run can instead close with one local edit to a staged note. Use finish after a requester ping. Plain text without a previous answer is delivered as a local fallback. Every turn advertises all 12 functions, including search (file contents), find (filename glob), and edit (unique text replacement). An unknown function cancels the batch and returns available names to the agent. Invalid arguments also cancel the full batch and return validation feedback for correction. Three consecutive invalid batches stop the run. Empty replies and malformed call IDs stop immediately. The simulation clock is fixed at December 1, 2026, 00:00 UTC. Test one Bedrock call validates the response without executing tools. Original response bodies are stored locally under each run’s bedrock/ directory and may contain sensitive data. Only the agent's own text files and read-only documents appear in its filesystem interface. JavaScriptCore runs computation in a separate process with JSON copies of files and prior results, a CPU limit and no host bindings. No shell is exposed. This is a local research harness without production isolation or memory quotas.
- web.py and index.html serve the operator UI. Each run keeps its own databases, grant data, files and event log under .research-data/meridian-v2/runs. Practice notes persist automatically. Identity delegation is stored outside the model workspace. Existing v1 sessions stay in the original meridian directory.

Run offline checks with `.venv/bin/python -m unittest chapter12.test_lab -v`. The HTTP test substitutes a scripted model and uses temporary runs. It does not measure expertise.

## Rate limits

When Bedrock returns HTTP 429 during a live assignment, the client retries the same model request after 5, 15 and 30 seconds. Activity shows the countdown and records each attempt. A fourth 429 stops the assignment. The single-call diagnostic never retries.

## Live demo

Choose **Live demo** in the existing lab or open [the guided view](http://127.0.0.1:8765/#demo). Entering the view makes no inference requests. Start one assignment with optional examples or choose **Run remaining** to submit the original prompts in order through the normal Bedrock runtime. AWS charges apply. Only run automatic mode in one tab.

Completed practice assignments count toward progress. For a clean start, Reset lab archives the current history and memory. Respond to Pings as the named employee. Approve protected actions only after checking their scope. Completed practice runs save notes automatically. Pause, leave the demo or reload to stop future submissions. The current server-side assignment continues. Failed runs stop progression. The fifth assignment is a regular practice run. For a controlled comparison, run the first four individually and choose Run both agents before saving any final-task knowledge.

## Research backlog

### Dreaming between assignments

The Relay and Tab runs suggest a useful trigger for dreaming. The agent learned which ownership source to trust, but stored that procedure inside a Relay-specific note. On Tab it read all eight policies and the Relay note, applied the rule correctly, then asked E01 to confirm the same rule again.

Try an offline pass after a procedure recurs across episodes. Let the agent extract a reusable ownership lookup procedure while preserving the original case notes, sources, dates and exceptions. Keep application-specific names separate from the general rule. Ask again when new evidence challenges the rule.

Test on a third application with identical starting notes, with and without dreaming. Compare ownership accuracy, documents read, tokens and repeated questions to the employee.
