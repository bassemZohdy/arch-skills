---
name: arch-governance
description: "Establish architecture governance and decision controls. Use when defining architecture standards and paved-road defaults, setting decision authority, running architecture reviews, managing exceptions and architecture debt, or maintaining a Technology Radar. Use arch-compliance for regulatory control design and audit requirements."
---

# Architecture Governance

Systematic approach to architecture governance.

## Deterministic process governance

For a DAP run, record framework, schema, rubric and configuration versions with the
baseline. Name the decision authority and reviewers; never infer approval from
silence or model confidence. Security, privacy, compliance, irreversible,
material-cost and cross-team impacts require the configured human disposition.
Unset relevant policy escalates and expired or unauthorized exceptions block the
affected decision.

Keep a frozen input manifest for evaluation. Generated reports are outside that
manifest and become stale when assessed requirements, design elements, ADRs,
reviews or configuration change. Process completeness, architecture fitness and
implementation verification remain separate reports.

## DAP contribution

For a DAP invocation, read `framework/contribution-contract.md` from the outer
package root (the repository root in a source checkout). Keep standalone tasks
within their requested scope. Use `assets/review-template.md` and record policy provenance and version, review type and authority, baseline-bound disposition, delegation limits, exception expiry and handoff/cadence owners.
Return evidence-linked proposals and VER plans, not invented approvals or delivery proof.

## Governance artifact, rule and gate catalog

For organization-wide or profile-specific architecture evaluation configuration,
model these separately instead of equating an uploaded document with a gate:

1. **Reference artifacts:** source/version/owner/effective dates, authority,
   scope, provenance and supersession; categories include external obligations,
   controls, policies, standards, principles, guidance, reference architectures,
   patterns, scoped approved decisions and authorized exceptions.
2. **Evaluation criteria:** reusable quality/conformance dimensions, each with
   a stable ID, description and optional references.
3. **Rules:** specific checks mapping criteria to applicability conditions,
   required evidence, evaluation method, severity, enforcement, source references
   and exception policy. Rules may have multiple sources; sources can justify
   multiple rules.
4. **Evaluation profiles:** versioned selections of rules and decision-area
   expectations, inheriting mandatory organization-level controls. Profile
   overrides must not silently disable binding requirements.
5. **Quality gates:** explicit thresholds/conditions over outcomes, with pass,
   fail and needs-review states; missing evidence is not an automatic pass.

A governance administrator or architecture committee configures profiles;
a submitter supplies the candidate architecture. These are authorization roles,
not job titles. Keep profile ownership, approval, exception authority, audit
history, effective configuration and review identities in the consuming platform.
Do not make all artifact types mandatory for every architecture.

<!-- needs-scripts:start -->
Write a draft profile or exception in the format of
`review-catalog/evaluation-profile.schema.json` or
`review-catalog/evaluation-exceptions.schema.json` in the outer package root, with the
status `draft` or `pending`. `review-catalog/catalogs/core.catalog.json` is a proposed
starting set of rules and not an approved standard. Leave the approval to the person who
holds that authority.
<!-- needs-scripts:end -->

## Structured governance discovery

Use `arch-interview` to elicit proposed governance artifacts, principles,
standards, decision options, evaluation criteria, rules, profiles and gates.
Verify authority and external obligations independently; an interview never
approves a policy, automatically creates a mandatory gate or waives controls.

## Workflow

```
1. Define Standards → What rules apply?
2. Establish Processes → How to comply?
3. Create Board → Who decides?
4. Implement Reviews → When to review?
5. Monitor Compliance → Are we following rules?
6. Manage Exceptions → What if we can't comply?
```

## Step 1: Architecture Standards

### Standard Types

| Type | Description | Example |
|------|-------------|---------|
| **Principles** | High-level guiding rules | "Use cloud-native services" |
| **Patterns** | Approved design patterns | "Use API Gateway pattern" |
| **Standards** | Specific technology standards | "Use PostgreSQL for databases" |
| **Guidelines** | Recommended practices | "Prefer REST over SOAP" |

### Architecture Principles

| Principle | Description |
|-----------|-------------|
| **Business Alignment** | Architecture supports business goals |
| **Simplicity** | Prefer simple solutions |
| **Reusability** | Leverage existing components |
| **Interoperability** | Systems should communicate easily |
| **Security** | Security by design |
| **Scalability** | Design for growth |
| **Maintainability** | Easy to modify and extend |

## Step 2: Architecture Board

### Board Structure

The roles below are illustrative. Apply the organization's recorded decision
rights, quorum and conflict-of-interest rules; a chair title does not itself
grant unilateral authority. Never let an author self-approve a required review.

| Role | Responsibility |
|------|----------------|
| **Chair** | Leads reviews, final decisions |
| **Members** | Domain experts, senior architects |
| **Secretary** | Documents decisions, maintains records |
| **Stakeholders** | Business representatives |

### Board Activities

| Activity | Frequency |
|----------|-----------|
| **Architecture Reviews** | Per project |
| **Standards Updates** | Quarterly |
| **Technology Radar** | Monthly |
| **Exception Reviews** | As needed |

## Step 3: Review Process

### Review Types

| Type | Scope | Trigger |
|------|-------|---------|
| **Pre-Project** | Initial design | New project |
| **Milestone** | Progress review | Project phases |
| **Ad-Hoc** | Specific concern | Issue raised |
| **Audit** | Compliance check | Scheduled |

### Review Checklist

- [ ] Principles compliance
- [ ] Standards adherence
- [ ] Pattern usage
- [ ] Security review
- [ ] Performance review
- [ ] Cost review
- [ ] Risk assessment

## Step 4: Exception Management

### Exception Process

1. **Request** - Document exception need
2. **Assess** - Evaluate risk and impact
3. **Decide** - Approve or deny
4. **Document** - Record decision and rationale
5. **Monitor** - Track exception status

Every exception needs an owner, affected control or standard, compensating
control, expiry/review date, risk rationale and explicit approving authority.
Expired, unauthorized or materially changed exceptions block the affected gate
until renewed or remediated.

### Exception Categories

| Category | Description | Approval |
|----------|-------------|----------|
| **Technical** | Technology exception | Architecture Board |
| **Process** | Process exception | Management |
| **Resource** | Resource exception | Finance |

## Step 5: Architecture Debt

### Debt Categories

| Category | Description |
|----------|-------------|
| **Standards Debt** | Non-compliant implementations |
| **Pattern Debt** | Missing or incorrect patterns |
| **Technology Debt** | Outdated technologies |
| **Process Debt** | Skipped reviews |

### Debt Management

1. **Identify** - Track exceptions and deviations
2. **Assess** - Evaluate risk and impact
3. **Prioritize** - Focus on high-risk items
4. **Remediate** - Plan and execute fixes
5. **Prevent** - Update standards to prevent recurrence

## Step 6: Compliance Monitoring

### Compliance Metrics

| Metric | Target |
|--------|--------|
| **Standards Compliance** | > 90% |
| **Review Coverage** | 100% of projects |
| **Exception Rate** | < 10% |
| **Debt Trend** | Decreasing |

Targets are organization-specific signals, not universal compliance thresholds.
Set them from risk appetite and baseline, and publish the definition, sampling
window, owner and action for every metric.

### Monitoring Tools

| Tool | Purpose |
|------|---------|
| **Architecture Repository** | Store standards, decisions |
| **Review Tracking** | Track review status |
| **Exception Management** | Manage exceptions |
| **Reporting** | Compliance dashboards |

## Examples

- Set up an architecture board and review cadence for a 10-team engineering org.
- Define an exception process for teams that cannot meet the database standard.
- Build a compliance dashboard tracking standards adherence and architecture debt.

## Common Gotchas

- Governance that only says no becomes a bottleneck; pair standards with paved-road defaults.
- Untracked exceptions silently become the de facto standard.
- Manual review boards do not scale; automate repeatable checks with fitness functions.
- A paved road needs an escape path: make exceptions visible, time-boxed and cheaper to govern than untracked divergence.

## Further Reading

- `references/awesome-architecture.md` — Curated external articles, videos, libraries, and samples per topic (awesome-architecture.com)
- `references/governance-deep-dive.md` — Governance Deep Dive
- `references/governance-reference.md` — Architecture Governance Reference

## Cross-skill handoff

Consume findings from arch-review and proposed decisions from arch-decision. Return
named decision rights, proportionate review triggers, time-boxed exceptions and
disposition evidence; let arch-fitness automate only measurable policy. Boards and
cadence are options for the organization, not prerequisites for a small team. Keep
policy adoption separate from demonstrated compliance through arch-compliance.

## Related Skills

- **arch-fitness** - Automated enforcement of standards
- **arch-decision** - Structured decision-making the board can ratify
- **arch-review** - Review process the board consumes
