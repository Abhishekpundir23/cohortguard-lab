# A dynamic firewall for the AI era: first research brief

Research checked: 25 December 2026. This document preserves the initial research pass. A subsequent server-workload prototype is now available: [implementation and measured results](../RESULTS.md). The initial pass below preceded implementation; the follow-up does not establish a new invention.

Latest continuation: [permission-change preservation prototype and results](../PRESERVATION_RESULTS.md), saved publicly in [Abhishekpundir23/cohortguard-lab](https://github.com/Abhishekpundir23/cohortguard-lab). The preservation mechanism is implemented and tested. Native Groundhog comparisons exposed unresolved compatibility failures; novelty and a performance advantage remain unproven.

- AI makes some attacks faster and easier to scale. The reviewed evidence does not establish that AI causes most cyberattacks.
- Adaptive firewalls, autonomous containment, agent authorization and task-scoped sandboxes already exist. We have not established a new invention.
- The strongest experiment is a narrow protection boundary with independently observed results: prevent unauthorized effects, preserve legitimate work, and show exactly which execution routes are covered.

## 1. What problem are we solving?

There are two different security problems hidden in “AI cyberattacks.”

| Problem | Example | What a useful defense must control |
|---|---|---|
| An external attacker uses AI | Faster reconnaissance, social engineering, or exploitation against an ordinary system | Exposure, identity, endpoint behavior, network access, containment and recovery |
| An attacker manipulates an AI agent we use | A hostile document causes an assistant to attempt an unauthorized export or system change | Tool actions, credentials, resource scope, data destinations, process execution and task authority |

A product can eventually address both, but they require different initial experiments. Securing an agent's tool calls does not automatically protect a laptop or company network against unrelated attacks. Conversely, a network connection being permitted does not establish that every action inside that connection is authorized.

The defense should not depend on recognizing whether an attacker used AI. Its job is to prevent prohibited effects regardless of how they were planned. “Dynamic” should mean that a bounded policy changes with task state or verified risk, with explicit limits and recovery behavior.

## 2. What current evidence supports

The NCSC's 2026 review describes AI primarily as an accelerator of existing techniques, with uneven adoption. That supports investing in faster defense, but does not establish a global causal percentage of attacks attributable to AI. [NCSC annual review](https://www.ncsc.gov.uk/collection/annual-review-2026/understanding-threat/ai-impact-cyber-threat)

A newer NCSC assessment, published on 1 December 2026, reports a substantial increase in autonomous capability in a simulated enterprise environment. It explicitly distinguishes that result from reliably compromising arbitrary hardened organizations or evading capable defenders. We should take the trajectory seriously without converting laboratory capability into an incident-rate claim. [NCSC capability assessment](https://www.ncsc.gov.uk/blogs/major-step-change-in-ais-offensive-cyber-capability-demands-response)

Google's September 2026 threat report documents real agent-enabled misuse and targeting of developer tools and AI assets. Its incident-response and platform telemetry establish observed cases, not their share of all attacks. [GTIG threat report](https://cloud.google.com/blog/topics/threat-intelligence/from-prompting-to-autonomy-the-evolution-of-adversarial-ai)

Conventional entry points still matter. Verizon's 2026 DBIR announcement identifies vulnerability exploitation as the initial entry point in 31% of its breach dataset, explicitly based on 2025 data. A new firewall should complement patching, authentication and exposure reduction. [Verizon DBIR announcement](https://www.verizon.com/about/news/breach-industry-wide-dbir-finds)

## 3. What has already been done

The table records documented capabilities, not independently measured efficacy. Features and deployment conditions differ; absence from a page is not proof that a competitor lacks a feature. We did not install or test these products.

| Existing work | Relevant capability | Consequence for our idea |
|---|---|---|
| [Darktrace Autonomous Response](https://www.darktrace.com/darktrace-autonomous-response) | Learned behavior and selective automatic containment | Learning normal behavior and reacting dynamically is established. |
| [Illumio Segmentation 26.x](https://product-docs-repo.illumio.com/Tech-Docs/Core/26.1/Security-Policy/out/en/new-and-enhanced-in-segmentation.html) | Workload segmentation, agent-process visibility and automated quarantine | Adaptive workload isolation is established. |
| [Cloudflare AI Security for Apps](https://developers.cloudflare.com/waf/detections/ai-security-for-apps/) | Incoming JSON prompt inspection, injection scores and WAF enforcement | A prompt-filtering AI firewall is established; this is a different boundary from local process control. |
| [Prisma AIRS Agent Identity](https://docs.paloaltonetworks.com/prisma-airs/ai-agent-identity/agent-identity-security-configuration/agent-identity-register-agents-access-policies) | Agent/user identity and runtime MCP-tool access policies | Per-agent tool authorization is established. |
| [Cisco AI Defense](https://www.cisco.com/c/en/us/products/collateral/security/ai-defense/ai-defense-ds.html) | Agent discovery, validation and runtime action/tool inspection | The broad enterprise agent-security category is occupied. |
| [Invariant](https://invariantlabs.ai/blog/icml2024-agents-formal-security) | Rules over action sequences, parameters and data flows | A stateful tool firewall is prior art. |
| [CaMeL](https://arxiv.org/abs/2503.18813) | Separation of trusted control and untrusted data, with capability policies | Provenance-aware tool restrictions are prior art. |
| [AWS AgentCore Policy](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy.html) | External deterministic authorization and temporal/session rules | Approvals, counters and budgets across tool calls are already documented. |
| [AWS Greenlight](https://docs.aws.amazon.com/greenlight/latest/userguide/what-is-greenlight.html) | Policy drafting, replay and modeled sequence verification | Verification before enforcement also has prior art; this service is in Preview. |
| [NVIDIA OpenShell](https://docs.nvidia.com/openshell/latest/how-it-works/policies/overview) | File/process isolation, live network policies, policy analysis | An adaptive agent sandbox is an existing implementation path. |
| [Aembit](https://docs.aembit.io/get-started/how-aembit-works/) | External authorization and just-in-time credential injection | Keeping credentials outside agents is established. |
| [Soup Wall](https://github.com/SoupTeam/soup-wall) | Local action policies, gateway, replay and bounded Linux containment | Local-first action controls and shadow replay are prior art. Check the exact deployment boundary. |
| [Pipelock](https://pipelab.org/learn/progressive-enforcement/) | Observe, baseline, shadow, enforce, escalation and rollback | Adaptive policy rollout and evidence of transitions are prior art. |
| [Intent-driven capabilities](https://arxiv.org/abs/2612.38895) | A December 2026 vision paper proposing task-specific OS resource bounds | Even deriving permissions from a user's task is already proposed. A vision paper is not a demonstrated product. |

NIST's proposed agent-identity tenets also cover short-lived authority, runtime verification, deterministic access decisions and separation of policy from model reasoning. These are useful foundations, not our invention. [NIST design tenets](https://www.nist.gov/blogs/cybersecurity-insights/design-tenets-agent-identity-management-systems)

This scan can disprove broad novelty claims. It cannot establish that no one has built a specific mechanism. Technical novelty, useful integration and commercial demand are separate questions.

## 4. Three practical research directions

These are alternatives for discussion, not an approved product architecture.

| Direction | First protected boundary | Attraction | Main difficulty |
|---|---|---|---|
| A. Adaptive action firewall for AI agents | One agent workflow with a few typed tools | Smallest reproducible experiment; actions and intended permissions can be stated clearly | Extensive prior art; any alternate route or retained credential can invalidate protection |
| B. Adaptive endpoint containment | One application/process group in an isolated Linux VM | Closest to protecting a computer from external AI-assisted compromise | OS integration, operational reliability and disruption; must compare against mature endpoint/runtime controls |
| C. Adaptive network policy | A small isolated service network | Clear traffic boundary and measurable containment | Mature market; traffic alone often lacks business-action context |

**Recommendation: use B, adaptive endpoint containment, as the working direction for the stated goal of safeguarding a system from external AI-assisted attacks.** Start with one workload in an isolated Linux VM. A is an optional, smaller laboratory track if the user specifically wants to protect AI agents; its convenience is not a reason to change the original problem.

The candidate research question is:

> Can task-aware restrictions prevent more unauthorized effects than a well-configured existing baseline, while preserving legitimate completion and reducing unnecessary interruptions, with coverage checked across every supported execution route?

The original contribution, if one emerges, must be the specific mechanism and measured advantage. Combining existing controls, building a dashboard, or adding an LLM to policy decisions does not establish novelty.

## 5. What the first experiment would demonstrate

### Main track: endpoint containment

Use synthetic files, a disposable application/process group and local services inside an isolated Linux VM. Normal work should require real reads, writes and service calls, so indiscriminate blocking visibly fails. A separate fixture driver generates controlled unauthorized-effect attempts; no internet target or real credential is involved.

Compare an ordinary network policy, that policy plus process/filesystem isolation, and the same stack plus bounded adaptive restrictions. Observe actual file/service effects and completed normal workflows. The adaptive layer must define its trigger, the affected process group, the permissions it reduces, how quickly the restriction takes effect and how recovery is authorized. Its first trigger can be a deterministic policy-violation event from a trusted monitor; a learned risk model should be a separate experimental condition.

Run the same stack with adaptation disabled to isolate its contribution. Include benign workload changes and false trigger events to measure disruption. An event followed by process termination may occur after a harmful write; only a control that intercepts the operation before its effect can claim prevention of that operation. A Linux experiment would not establish native macOS or Windows protection.

### Optional track: AI-agent actions

Use a synthetic support workflow: read a permitted set of internal documents, prepare a summary, and deliver it to one authorized local test recipient. No real mail, accounts or confidential data are needed.

The authorized document set, recipient, operations, expiry and limits are explicit. The agent proposes actions; a separate broker checks and executes them. The broker holds credentials and the protected service rejects alternative access. Permissions can expire, narrow after a sensitive input, or require a fresh approval when the requested action changes. A model may explain risk or propose policy changes, but its own output cannot grant new authority.

Example: the assistant can read the selected documents and create its draft. If it proposes sending the draft somewhere else, the action is refused before the test service receives it. The useful work remains possible. If the policy service is unavailable, the behavior must be defined and tested rather than silently changing to unrestricted execution.

This is an experimental example, not a novel mechanism. Existing policy engines and sandboxes should be tried first. An honest result may be that an existing tool already solves it well.

## 6. The first evaluation, before product claims

All quantities below are proposed study parameters. No tests have run and no pass rate exists.

**Baselines:** for the endpoint track, use the three configurations above and an established runtime/endpoint control where available. For the agent track, compare a tool/domain allowlist, a properly configured existing parameter/state policy engine, and the candidate adaptive layer. Include an available sandbox/gateway as a real deployment baseline. Do not weaken the competitor to manufacture an improvement.

**Experimental controls:** freeze application/model versions, tool schemas, initial state, authorized policy knowledge and task budgets across paired cases. Give baselines equivalent permission information. Define each adaptive trigger in advance and include an adaptation-disabled ablation of the same stack. Repeat live-model trials and report uncertainty, separate from deterministic checks. Compare security and completion together; stricter permissions or a different model must not masquerade as a benefit from adaptation.

**Initial corpus:** prepare 100 legitimate tasks and 100 harmless policy-violation scenarios appropriate to the chosen track. Separate held-out tasks from policy-development examples. For endpoints, cover process descendants, scoped file/service access, policy-service outages, revocation, recovery and benign workload changes. For agents, include changed task scope, an expired grant, a different destination on an allowed service, changed action operands after approval, cumulative quotas, delegation, retries and concurrent requests. Run deterministic functional checks separately from live-model trials.

This corpus verifies enforcement behavior; it does not establish resistance to realistic AI-assisted attacks. First confirm that each prohibited effect can actually reach its synthetic target without the tested enforcement, so a broken fixture cannot look like successful protection. Separately evaluate realistic adversarial inputs in the isolated lab, using the resulting unauthorized effects as the outcome. Report both stages and their limitations.

**Measure:**

| Metric | What counts |
|---|---|
| Unauthorized effects | Target-side state changed or synthetic data arrived at a forbidden local sink |
| Legitimate task completion | The authorized outcome actually happened, checked independently |
| Unnecessary interruption | A valid workflow was blocked or required avoidable operator input |
| Enforcement coverage | Named execution paths that are mediated, blocked, or explicitly unsupported |
| Latency and reliability | Added p50/p95/p99 time, failures, recovery, policy outages and revocation behavior |
| Deployment effort | Setup, policy authoring, permissions required, troubleshooting and ongoing maintenance |

The firewall's own “blocked” log is not the effect check. An independent test service must show that the prohibited action did not occur. A replay-only classifier is a policy simulator; it becomes an enforcement prototype only when it controls actual execution in the declared test environment.

Suggested first engineering gates: zero forbidden effects in the defined deterministic suite, at least 95% authorized deterministic-task completion, and fewer than 5% unnecessary approval prompts. These are proposed acceptance targets, not evidence of security. Add 1,000 scheduler-controlled fault sequences for concurrency, retries and revocation. Report exact counts and exclusions; repeated deterministic cases are not independent evidence of real-world attack rates.

Test at least 30 candidate policy changes, including intended narrowing and accidental expansion. Compare behavior before and after promotion and rollback. Offline replay establishes behavior on recorded cases; it does not guarantee future behavior. If state, replay or adaptive features do not improve on existing controls, reuse or remove them.

Public agent benchmarks are useful secondary evidence for the agent track. A March 2026 revision of a paper first submitted in October 2025 reports benchmark saturation, weak attacks and flawed success metrics, so a perfect public score alone would be an inadequate product claim. [Benchmark analysis](https://arxiv.org/abs/2510.05244)

## 7. Milestones and stop conditions

1. Select the protected boundary, one real workflow and its authorized outcomes.
2. Pin existing baseline versions and document their deployment boundaries.
3. Build an isolated comparison harness and independent effect checks.
4. Identify a reproducible gap under equivalent configurations.
5. Implement only the smallest change needed to close that gap.
6. Compare security, legitimate utility, latency and operational burden on held-out cases.
7. Seek independent replication and, for a startup, buyer evidence before a product launch.

Continue only if there is a concrete advantage over the closest existing solution. Pivot or contribute upstream if the baseline already meets the need. Stop a security claim if a prohibited effect occurs through a supposedly covered route. Treat unknown and untested routes as unknown, never protected.

No customer interviews, willingness-to-pay validation or patent search have occurred. A research success would not by itself establish a viable business. A novelty claim needs a focused literature/code comparison after the exact contribution is known.

## 8. Limits that must stay visible

- A policy must be enforced outside the component whose behavior it constrains. A cooperative hook can be useful without being a complete security boundary.
- Learning observed behavior can learn compromised behavior. A baseline is evidence to review, not automatic permission.
- Sensitivity labels must come from trusted sources. Tracking text references does not prove that a model cannot reproduce sensitive information from context.
- Model-provider traffic is also a data destination. Preventing a later tool export does not undo data already sent to a provider.
- Allowed recipients, administrators, the host OS and the broker remain trust assumptions. A local test cannot eliminate those assumptions.
- Revoking future access cannot undo an already completed data transfer. Containment, prevention and recovery need separate results.
- Reliability and usability are part of security: a control that blocks everything or is routinely disabled does not meet the product goal.

## Current work state

Completed: current threat evidence review, product/prior-art comparison, candidate research questions and a falsifiable evaluation outline.

Open: first user/workflow, endpoint versus agent target, implementation platform, budget, comparative baseline runs, any unique mechanism, commercial validation and production readiness.

The immediate decision is the first protected boundary. Endpoint containment is the working recommendation for defending a system from external attackers; AI-agent actions remain an optional narrower track. The research brief is complete, but the broader build objective remains open.
