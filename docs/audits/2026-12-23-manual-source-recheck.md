# Manual recheck of blocked sources and awesome-architecture notes (2026-12-23)

Scope: the six URLs that [2026-11-06-link-recheck.json](2026-11-06-link-recheck.json) marked
`unverified`, and the dated "no dedicated section" notes in each
`skills/*/references/awesome-architecture.md`. Checked by fetching the pages with a
browser-grade fetcher, not by the repository's own probe, which these sites block.

| URL | Result |
| --- | --- |
| `ecfr.gov/current/title-45/.../section-164.316` | Resolves; shows 45 CFR 164.316 (policies, procedures and documentation), up to date as of 2026-12-21. The earlier redirect to `unblock.federalregister.gov` is the bot block on scripted probes. The URL is stable; no replacement needed. |
| `eur-lex.europa.eu/eli/reg/2016/679/oj/eng` | Resolves; "Regulation - 2016/679 - EN - gdpr - EUR-Lex". The earlier HTTP 202 is a challenge page for scripted probes. |
| `hhs.gov/hipaa/.../laws-regulations/index.html` | Resolves; "Summary of the HIPAA Privacy Rule". The PHI definition cited in `arch-compliance` matches the page text. |
| `iso.org/standard/72089.html` | Resolves; ISO/IEC/IEEE 29148:2018, published, confirmed in 2024, stage 90.92 (to be revised), DIS 29148 under development. |
| `iso.org/standard/74393.html` | Resolves; ISO/IEC/IEEE 42010:2022, published. |
| `docs.google.com/document/d/1CiBfGY_...` | Not verifiable: access-restricted (HTTP 401). `docs/framework-review.md` already says so. |

awesome-architecture.com notes: the site builds its section list from the folders of
`mehdihadeli/awesome-software-architecture` (its README says the web app uses the same
hierarchy). The repository tree at its latest commit (2026-11-25) has no accessibility,
compliance, governance, cost/FinOps, feature-flag, fitness-function, metrics,
orchestration or usability topic, and its only testing page is
`distributed-systems/microservices/testing.md`. All nine dated notes remain accurate, so
no skill text changed. The rendered site itself was not opened.
