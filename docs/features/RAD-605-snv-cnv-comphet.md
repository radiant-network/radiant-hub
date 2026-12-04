# RAD-605: Detect SNV × CNV compound heterozygotes and classify their phase

## Story

- **Link:** [RAD-605](https://ferlab-crsj.atlassian.net/browse/RAD-605)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branch (all repos):** `feat/rad-605-snv-cnv-comphet`
- **Acceptance criteria** (copied from the story on 2026-12-04; the story's Rules table holds P1 to X1 and T1 to T6):
  - **AC1:** a pair is listed only if the SNV and the CNV pass every eligibility rule (P1 to X1).
  - **AC2:** the status of an eligible pair is the first matching row of the status table (T1 to T6).
  - **AC3:** in the SNV table and the CNV table of a case, each variant of a pair shows its partners, the gene and the status, and the user can filter the variants that have a pair.
  - **AC4:** a case imported again has its pairs replaced, not added.
  - **AC5:** a user without access gets 403.

## Chosen approach

**Summary:** the ETL applies every rule. It stores each SNV × CNV pair of a proband in a new per-tenant table, and writes on each SNV and CNV occurrence whether it has a pair and its partners, as RAD-39 does with `has_comphet` and `comphet_genes`. The portal reads these columns, with no rule logic, and joins the pair table only for the partner filter.

### etl

- **New table:** `germline__snv_cnv__comphet` (name to confirm), per tenant, one row per proband sequencing × SNV × CNV × gene: `part`, `seq_id`, the SNV `task_id` and `locus_id`, the CNV `task_id` and `cnv_id`, `symbol`, `status` (`HC`, `HC_CANDIDATE`, plus a third value if cis pairs are stored), the status rule (`T1` to `T6`) for traceability, and two flags: `snv_passes_frequency` (S2) and `cnv_passes_frequency` (C3, C4) (names to confirm). A pair counts when both are true.
- **New occurrence columns:** on `germline__snv__occurrence` and `germline__cnv__occurrence`, a boolean (the variant has a pair that passes the frequency rules) and the list of its partners with gene and status (names to confirm). Added by an `ALTER TABLE` migration, last in each table.
- **Pair insert:** in `import_part` phase 5, after the CNV frequencies, in the serial chain of StarRocks writes. Loaded with a partition swap, as the RAD-39 pairs are. The copy step drops a pair when its SNV task or its CNV task is re-imported or deleted, so a re-import replaces its pairs (AC4). A new CNV task pairs with the SNVs already loaded for the same sequencing. It keeps the pairs that fail a frequency rule, with their flags, because a later import can lower the cohort frequency.
- **CNV set:** the slivar CNV set when the sequencing has one, else the DRAGEN set. A DRAGEN set already loaded stays next to a later slivar set, so this rule prevents duplicate pairs.
- **Frequency re-check (C3, C4, S2):** right after the pair insert, one step sets the two flags of every pair of the tenant from the current frequencies: the SNV flag from the SNV sources, the CNV flag from the CNV sources. Both frequency tables are per tenant and rebuilt at each import. Imports run daily, after the case scheduler, so the flags are current as of the last import, like the frequency columns the portal already shows.
- **Occurrence columns write:** after the re-check, a partition swap rewrites the occurrence columns of the imported part and of each part whose flags changed. The SNV occurrences of the imported part are written a second time, because they are inserted in phase 4, before the CNVs.
- **Open-data refresh:** `reannotate_open_data` changes the SNV consequences and gnomAD, the CNV gnomAD, and the gene and exon sources. At its end, it rebuilds the pairs of every part, re-checks the flags and rewrites the occurrence columns of the parts whose pairs changed.
- **Pairing (P1, P2):** the SNV consequence on the gene's MANE Select transcript (`snv__consequence.is_mane_select`), against the CNVs of the same sequencing whose overlap with that gene hits a coding exon. The MANE transcript of each gene comes from `gene_reference_transcript`. How to tell coding exons is not decided yet (see options).
- **CNV rules (C1, C2):** `cn` and `type` of `germline__cnv__occurrence` (germline `type` is `GAIN`, `LOSS` or `UNKNOWN`); a breakpoint inside the gene from the CNV and `ensembl_gene` coordinates.
- **SNV rules (S1):** `vep_impact`, `consequences` and `spliceai_ds` of the MANE consequence. The list of retained consequences is an open question.
- **Sex (X1):** `sex` of `staging_sequencing_experiment` (portal values `male`, `female`, `unknown`).
- **Phase (T1 to T6):** the SNV `ad_ratio`; the SNV `parental_origin` and the CNV `parental_origin`. They share one value set (`MOTHER`, `FATHER`, `BOTH`, `DENOVO`, `AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`). The CNV value exists only on the slivar CNV set.
- **Data QA:** both sides of every pair exist in the tenant's SNV and CNV occurrences of the same sequencing; `status` and the rule in their dictionaries, kept in sync with the portal facets and labels.
- **Readers:** the portal backend (new). The MCP sees the table and columns through SQL; its CI checks that its schema copy is a subset of the ETL schema, so additions do not break it.

### portal (backend)

- **Fields:** on the germline SNV and CNV occurrence routes (list, count, aggregate, statistics), the boolean (filter, facet) and the partners list (list only), read from the occurrence columns as `has_comphet` and `comphet_genes` are. A partner filter joins the pair table only when the query uses it, as `comphet_of` does.
- **Access (AC5):** the routes keep the tenant access check and the `can_search_case` action of the occurrence routes.
- **Contract:** additive. OpenAPI, TS and Python clients regenerated; test DDL, fixtures and local docker DDL get the new table and columns.

### portal (frontend)

- **Display:** in the SNV and CNV tables of a case, a column with the partners, gene and status, a boolean facet, and a click that opens a new query with the gene and partner pills, as the RAD-39 compound het cell does.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new per-tenant pair table, new SNV and CNV occurrence columns (migration), pair insert and copy, frequency re-check, occurrence columns rewrite, `import_part` phase 5 chain, `reannotate_open_data`, table mapping, data QA, upgrade note | new / modified |
| portal (backend) | germline SNV and CNV occurrence fields and query builders, OpenAPI, TS and Python clients, test DDL and fixtures, local docker DDL | new / modified |
| portal (frontend) | germline SNV and CNV table settings, a new cell, facet config, EN/FR translations | new / modified |
| opendatalake | CDS coordinates of the transcripts, only if that option is chosen | modified (if chosen) |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Build the SNV × CNV pairs and their status | etl | Migration (pair table, occurrence columns), pair insert and copy, rules P1 to X1 and T1 to T6, frequency re-check, occurrence columns rewrite in `import_part` and `reannotate_open_data`, data QA, unit and integration tests, upgrade note | Coding exon decision (with B2, an opendatalake task first), VAF limit, S1 consequences, uncertain origins, cis pairs, cohort columns | yes (new table and columns, no reader) |
| 2 | Expose the pairs | portal (backend) | Fields and partner filter on SNV and CNV routes, OpenAPI, clients, test DDL and fixtures, tests | Task 1 | yes (additive) |
| 3 | Labels | portal (frontend) | EN/FR: column, facet, `HC`, `HC_CANDIDATE` and the status reasons, validated by the geneticists | — | yes |
| 4 | UX | portal (frontend) | How the cell shows several partners and the status in both tables, mockup validated | — | yes |
| 5 | Pairs column, facet and click | portal (frontend) | Column and cell in both tables, boolean facet, click opens a new query with the gene and partner pills | Tasks 2, 3, 4 | yes once 2 is deployed |

## Merge and rollout order

1. opendatalake: the CDS coordinates, only if B2 is chosen. Without them, task 1 has no coding exons.
2. etl: task 1. Before the deploy, run the migration in every `<tenant>_tenant` database: the pair table and the occurrence columns. An import creates per-tenant tables only for the tenants it loads, so without the migration the pair insert fails, and the portal fails on the tenants with no new import.
3. portal backend: task 2, after step 2 in each environment. Otherwise the routes fail on a missing table or column.
4. portal frontend: tasks 3 and 4, then 5.

No feature flag. No backfill: loaded cases get pairs when they are imported again.

## Test strategy

### etl

- **AC1, AC2:** StarRocks integration tests with fixture SNVs and CNVs, one per rule: each eligibility rule rejects one pair; each status row (T1 to T6) gives its status; a male on chrX gives no pair.
- **AC1 (frequencies):** a pair of another part changes its CNV flag and its occurrence columns when a new import makes its CNV common, and again after `reannotate_open_data` changes its gnomAD frequency.
- **AC4:** re-import of the SNV task, then of the CNV task, replaces their pairs; a sequencing with the DRAGEN and the slivar sets gives each pair once.
- **Data QA:** both sides of every pair are occurrences of the same sequencing.

### portal (backend)

- **AC1, AC3:** integration tests: the partner filter returns exactly the partners; the boolean facet counts; a pair with either flag false is not shown.
- **AC5:** the routes answer 403 to a user without the tenant grant.

### portal (frontend)

- **AC3:** Vitest on the cell (several partners, both statuses, empty) and on the click. Cypress: one new spec on the SNV and CNV tabs of a seeded trio.

### QA (manual)

- **AC1, AC2:** one trio and one solo case on QA with a known deletion, checked by a geneticist in IGV.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data | Same tenant access check as the occurrence routes; StarRocks reads run as the user. |
| Genomic formats or data: coordinates, MANE coding exons, read-depth breakpoints | Fixtures pin the exon and breakpoint edges; the coding exon source is a decision before task 1. |
| Clinical rules: a false HC | Each pair stores the rule that set its status; HC only from T1 and T5; the QA case is checked by a geneticist. |
| Traceability: frequencies and open data change over time | The flags are re-checked at each daily import, and the pairs are rebuilt after each open-data re-annotation; the stored rule explains the status, and the two flags show which side fails a frequency rule. |

## Frozen scope

### all

- SNV × SNV pairs (RAD-39), CNV × CNV pairs, somatic cases.
- ACMG/ClinGen classification of the CNV.
- Kinship check (KING, peddy) and IGV confirmation of de novo calls.
- No change to the Nextflow pipelines.
- No backfill of loaded cases. No change to the MCP prompt.

### etl

- No gnomAD v4 exome CNV source.

## Open questions

### etl

- **Coding exons:** see options considered.
- **Cost of the occurrence rewrite:** the SNV occurrences of each imported part are written twice, and a flag change rewrites another part. Proposal: measure on a WGS part in QA before the merge.
- **Cohort columns for C3 and S2:** the frequency tables split WGS and WXS. Proposal: use the `*_not_affected` columns of the proband's experimental strategy.
- **Trio with the DRAGEN CNV set only:** that set has no `parental_origin`. Proposal: treat it as no trio (T3).

### portal (backend)

- **AC5 wording:** access to occurrences is checked per tenant, not per case. Proposal: align the story's AC with that.

### story / product

- **Reviewer:** TBD.
- **VAF limit of T1 / T2:** which `ad_ratio` counts as "≈ 1"?
- **Retained SNV consequences (S1):** a VEP impact (`HIGH`, `MODERATE`) or a list of consequences?
- **Uncertain origins:** status for `AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`.
- **Cis pairs (T6):** store them with a third status for QA and audit, or drop them?
- **chrX for males:** keep PAR1 and PAR2 as autosomes? Not verified: how DRAGEN calls PAR in males.
- **CNV frequency grouping (Q2):** the cohort and gnomAD-SV frequencies group CNVs by 80 % reciprocal overlap, whatever exons they hit. Proposal: keep it, and confirm with the geneticists.
- **gnomAD:** the SNV column is `gnomad_v3_af`, filled from the `gnomad_joint_v1` contract table; which gnomAD release it holds is not verified here. No exome CNV source exists for WXS.
- **"Non atteints":** the ETL counts patients whose own case marks them `non_affected` (default `affected`). Confirm this meaning.

## Options considered

| Axis | Option | Behaviour | Modules | Pro / con | Effort |
|---|---|---|---|---|---|
| Coding exons | B2 | CDS start and end of each transcript added to the OpenDataLake transcript contract | opendatalake, etl | Exact / contract change in another module, which merges first | M |
| | B3 (lean until B2) | Any exon of the MANE transcript (`transcript_ids` of `ensembl_exon_by_gene`) | etl | No new data / a UTR-only CNV counts, against the spec | S |

## Approval

| | |
|---|---|
| Reviewer | TBD |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
