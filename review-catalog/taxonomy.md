# Review catalog taxonomy (proposal)

**Status:** Proposal, not an approved standard. This is a working vocabulary for the [review catalog schema](review-catalog.schema.json). It is not exhaustive and not normative: it does not claim to list every kind of architectural knowledge, and it is not a mapping to any standard or a claim of conformity with one.

The schema is the single source of truth for which values exist. A test fails when a schema value has no entry here, so this page cannot silently fall behind. Adding a value is an additive schema change.

## Source classifications

A source (`REF-`) is a reference artifact with provenance. Its classification says what kind of knowledge it holds, not whether anyone must follow it. Enforcement belongs to profiles in the consuming organization.

| Value | Meaning |
| --- | --- |
| `external_obligation` | A requirement imposed from outside the organization, such as a law or regulation. The catalog never infers whether it applies to a given organization. |
| `compliance_control` | A control from a compliance framework or audit scheme that an organization chooses or is required to meet. |
| `organization_policy` | A binding rule issued by the adopting organization. |
| `technical_standard` | A published specification or standard for technology, protocols, formats or practices. |
| `principle` | A broad design statement that guides many decisions without prescribing one outcome. |
| `guideline` | Recommended advice or a method that is not binding on its own. |
| `strategy` | A statement of direction over a period. |
| `roadmap` | A dated plan of intended change. |
| `reference_architecture` | A reusable architecture template for a class of systems. |
| `pattern` | A named, reusable solution to a recurring design problem in a stated context. |
| `anti_pattern` | A named, recurring solution that tends to cause problems, usually with a known remedy. |
| `scoped_decision` | A decision record whose validity is limited to a stated scope, such as an ADR approved for one system. |
| `waiver` | A time-limited or scope-limited exception to another source. |

The [core catalog](catalogs/core.catalog.json) deliberately holds only `technical_standard`, `guideline`, `pattern` and `anti_pattern` sources. The other classifications depend on one organization's laws, policies and decisions, so a generic catalog cannot supply them.

## Source authorities

| Value | Meaning |
| --- | --- |
| `external` | Issued by a standards body, regulator or similar institution outside the adopting organization. |
| `organization` | Issued by the adopting organization itself. |
| `community` | Published by an open-source project, foundation, research institute or author without binding authority over the organization. |
| `project` | A note curated by the maintainers of this repository. It carries no external authority. |

Authority says who issued a source, not whether it is enforced.

## Review dimensions

A criterion (`CRIT-`) assesses one dimension. The list is a working vocabulary that groups review concerns. It is not derived from, or mapped to, ISO/IEC 25010 or any other quality model.

| Value | What criteria in this dimension assess |
| --- | --- |
| `completeness` | Whether the required content is present. |
| `consistency` | Whether the parts of the design agree with each other. |
| `design_fitness` | Whether the design suits its stated requirements and constraints. |
| `security_privacy` | Whether security and privacy needs are addressed by verifiable controls. |
| `resilience` | How the design behaves under failure and how it recovers. |
| `performance_scalability` | Whether the design meets its performance and growth needs. |
| `data` | How data is modeled, owned, kept consistent and retained. |
| `integration_interoperability` | Whether components and external systems can exchange information reliably. |
| `maintainability_evolution` | How easily the design can be changed and kept healthy over time. |
| `deployment_operability` | Whether the design can be released, run and observed. |
| `technology_suitability` | Whether chosen technologies suit the problem and the team. |
| `trade_offs` | Whether significant decisions weigh alternatives and state their consequences. |
| `cost` | Whether the cost of building and running the design is understood. |
| `risks` | Whether risks are identified, assessed and owned. |

## Pattern and anti-pattern relationships

Schema 1.1.0 adds optional `relationships` between sources. They describe how knowledge connects; they do not rank or require anything.

| Type | Direction | Meaning |
| --- | --- | --- |
| `remedied_by` | from an `anti_pattern` to a `pattern` | The pattern is a documented remedy for the anti-pattern. |
| `related_to` | between two `pattern` or `anti_pattern` sources, in either order | The two are commonly discussed together. |

A relationship needs support in the sources' own text. The core catalog records only links that the repository's reference notes already state.
