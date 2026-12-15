# RAD-543: Treat "no value" as 0 in the population frequency filters

## Story

- **Link:** [RAD-543](https://ferlab-crsj.atlassian.net/browse/RAD-543). It absorbs [RAD-542](https://ferlab-crsj.atlassian.net/browse/RAD-542), which is closed: with this plan, the API format does not change.
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch:** one per sub-task, named after its Jira sub-task: `feat/rad-659-no-value-as-zero` (portal backend, [RAD-659](https://ferlab-crsj.atlassian.net/browse/RAD-659)), then [RAD-660](https://ferlab-crsj.atlassian.net/browse/RAD-660) (portal frontend and Cypress) and [RAD-661](https://ferlab-crsj.atlassian.net/browse/RAD-661) (mcp)
- **Acceptance criteria:** the criteria of RAD-542 and RAD-543 (read on 2026-12-14) describe a checkbox and an API option, which this plan drops. The criteria below replace them; RAD-543 is reworded to match once the plan is approved.
  - **AC1:** on a marked field, a filter whose range contains 0 (`<`, `<=`, `between 0 and x`) also returns the variants with no value.
  - **AC2:** on a marked field, a filter whose range excludes 0 (`>`, `between 0.001 and x`) returns the same variants as today.
  - **AC3:** the fields that are not marked return the same variants as today.
  - **AC4:** the total count and the other facets' counts include the same variants as the list.
  - **AC5:** the facet of each marked field has a tooltip saying that a missing value counts as 0.

## Chosen approach

**Summary:** on a fixed list of population frequency fields, the backend filter reads "no value" as 0. A filter such as `gnomad_af < 0.01` then also returns the variants absent from gnomAD. The UI, the API format and the generated clients do not change. Agreed with the product team on 2026-12-14; the field list, the tooltip and leaving the scores out are proposals that this review confirms.

### portal (backend)

- **Field property:** a new property on the backend field definitions marks a field whose "no value" means 0. It sits next to the existing per-field properties, such as the one that sorts empty values last.
- **Fields marked** (proposal; "absent" means "not observed in that population"):
  - SNV, germline and somatic: `gnomad_af`, `topmed_af`, `thousand_genome_af`;
  - CNV, germline and somatic: `gnomad_af`, `gnomad_sf`, `gnomad_sc`, `gnomad_ac`, `gnomad_sn`.
- **Filter:** on a marked field, the SQL reads the column with a default of 0. Every operator then behaves the same way, `not` included. No other field changes (AC3).
- **Joined sources:** TOPMed and 1000 Genomes are read from their own tables through a left join, so a variant they never reported has no value, as with gnomAD. The same rule applies.
- **Counts:** the list, the total count and the other facets' counts go through the same filter, so they hold the same variants (AC4).
- **Unchanged:** the stored data, the values the API returns (the SNV occurrence list already returns 0 for a variant with no gnomAD value; the CNV lists and the variant page return no value), the minimum and maximum shown in a numeric facet, the API format.

### portal (frontend)

- **Tooltip** (proposal): each marked facet gets a tooltip through the existing facet tooltip translations, for example "Variants absent from gnomAD count as 0", and on CNV "CNVs with no gnomAD match count as 0, every CNLOH among them". It holds for every operator: a range above 0 excludes these variants. No component change.
- **Cypress:** the expected counts of the filters on the marked fields change with the backend (the CNV counts with `gnomad_sf` and `gnomad_sc`; the SNV counts accept any number). The specs are updated.

### mcp

- **Guidance:** the occurrence tools (`prioritize_snv`, `case_cnv`) go through the portal API, so they get the new behaviour with no code change. Their docstring and the case agent's prompt say the opposite today ("`gnomad_af < 0.01` excludes variants absent from gnomAD"). Both are rewritten to say that a range containing 0 keeps those variants.
- **Unchanged:** the direct SQL tool reads StarRocks, where a missing value stays NULL, so its "`IS NULL OR`" guidance stays right.

### Effect for the user

- `gnomad_af < 0.01` returns more variants than today: the ones with a frequency under 1%, and the ones gnomAD never reported.
- `gnomad_af > 0.01` returns the same variants as today.
- A user can no longer exclude the variants absent from gnomAD with a frequency filter alone (accepted, see Risks).
- On CNV, gnomAD never matches a CNLOH or a CNV of unknown type, so `gnomad_sf < 0.01` keeps every one of them. A GAINLOH is matched as a gain, like a GAIN.
- Saved queries with a filter on a marked field return more variants after the deploy, with no change to the query.
- The MCP's occurrence tools go through the same filter and get the same behaviour, and their guidance is updated. Its direct SQL tool does not change.
- The scores (CADD, DANN, REVEL, SpliceAI, Exomiser) keep excluding the variants with no score: a missing score is not a score of 0.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| portal (backend) | field definitions (germline SNV, somatic SNV, germline CNV, somatic CNV, gnomAD, TOPMed, 1000 Genomes), numeric filter | modified |
| portal (frontend) | facet tooltip translations (EN/FR), facet configuration test | modified |
| portal (Cypress) | expected counts of the frequency filters | modified |
| mcp | occurrence tools docstring, case agent prompt | modified |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | "No value" as 0 on the frequency fields | portal (backend) | Field property, filter, the marked fields, unit and integration tests | — | yes |
| 2 | Tooltips and Cypress | portal (frontend, Cypress) | Tooltip translations of the marked facets and their configuration test, Cypress expected counts | Task 1 | yes once task 1 is deployed |
| 3 | MCP guidance | mcp | Occurrence tools docstring and case agent prompt: a range containing 0 keeps the variants with no value | Task 1 | yes once task 1 is deployed |

Three sub-tasks of RAD-543: the backend change moves the Cypress expected counts and makes the MCP guidance wrong, so each has its own sub-task. No UX task: the tooltip reuses the existing facet tooltip. The tooltip text is reviewed by the clinical team in task 2, so no separate Labels task.

## Merge and rollout order

1. portal backend: task 1. The filter results change as soon as it is deployed. Until task 2 is merged, the Cypress specs that check those counts fail.
2. portal frontend and Cypress: task 2, right after task 1. Its expected counts match only a backend that has task 1.
3. mcp: task 3, once task 1 is deployed. Before it, the agent steers users away from a frequency filter that now keeps the variants with no value.

No migration, no backfill, no feature flag.

## Test strategy

### portal (backend)

- **AC1, AC2:** unit tests on the filter of a marked field, with `<` and with `between` under a `not`. Every operator goes through the same column expression.
- **AC3:** the existing filter tests on unmarked fields keep their SQL.
- **AC1, AC4:** integration tests with fixture rows that have no value:
  - germline SNV `thousand_genome_af` (read from its own table through a left join): the list, the total count and another facet's counts, and the list when a consequence filter moves the whole filter into the join on the consequences;
  - germline CNV `gnomad_af`: the list and the total count;
  - somatic CNV `gnomad_ac`: an LOH with no gnomAD value is kept.

### portal (frontend)

- **AC5:** the facet configuration test (Vitest) checks that each marked facet has a tooltip.
- **AC1, AC4:** the Cypress count specs on the marked fields are updated to the new counts, checked on QA after task 1.

### mcp

- No automated test: no test pins the guidance text. Checked by reading, and by one agent question on the sandbox after task 1.

### QA (manual)

- **AC1, AC4:** on QA, one germline SNV case, one somatic SNV case and one CNV case: with `gnomad_af < 0.01` (`gnomad_sf` on CNV), the count equals the count in the range plus the count with no gnomAD value.
- **AC1:** the response time of a large WGS case with `gnomad_af < 0.01`, before and after. If it is slower, the filter can use an equivalent "or no value" condition instead; the result is the same.

## Risks and coverage

The tickets check no business risk. The behaviour changes below are intended; they are listed so that the reviewer accepts them.

| Risk | How it is covered |
|---|---|
| A user can no longer exclude the variants absent from gnomAD with a frequency filter | Accepted by the product team (the absent variants may be rarer still). A separate ticket adds an option if needed |
| Saved queries return more variants after the deploy | Intended. The facet tooltip explains it |
| QA logs the CNLOH or unknown-type CNVs kept by a gnomAD filter as a defect | Stated in this plan and in the reworded ticket |
| The nightly Cypress run fails between the two merges | Task 2 merged right after task 1 |
| The MCP agent gives wrong guidance on the frequency filters | Task 3, once task 1 is deployed |
| The filter is slower on large cases | Measured on QA (see test strategy) |

## Frozen scope

### portal (backend)

- No option in the API to switch the behaviour per request.
- No change to the scores and to the internal frequencies (already stored as 0 when there is no data).
- The search criteria of the other searches (cases, sequencing) do not change.

### all

- No change to the ETL or to the stored data.
- No change to the MCP tools' code or parameters: only their guidance text.

## Open questions

None. Each proposal in **Chosen approach** is confirmed or changed in review.

## Approval

| | |
|---|---|
| Reviewer | to be assigned |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
