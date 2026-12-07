# RAD-605: Detect SNV × CNV compound heterozygotes and classify their phase

## Story

- **Link:** [RAD-605](https://ferlab-crsj.atlassian.net/browse/RAD-605)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branch (all repos):** `feat/rad-605-snv-cnv-comphet`
- **Acceptance criteria** (copied from the story on 2026-12-04; the rules P1 to X1 and T1 to T6 are below):
  - **AC1:** a pair is listed only if the SNV and the CNV pass every eligibility rule (P1 to X1).
  - **AC2:** the status of an eligible pair is the first matching row of the status table (T1 to T6).
  - **AC3:** in the SNV table and the CNV table of a case, each variant of a pair shows its genes, the number of partners and the status, a click lists the partners, and the user can filter the variants that have a pair (updated 2026-12-07).
  - **AC4:** a case imported again has its pairs replaced, not added.
  - **AC5:** a user without access to the tenant's cases gets 403.
- **Rules** (copied from the story on 2026-12-07; "Plan" marks where this plan differs):

  | # | Applies to | Eligibility rule (all must pass) |
  |---|---|---|
  | P1 | SNV | In gene G: a consequence on the MANE Select transcript of G. |
  | P2 | CNV | Overlaps at least one coding exon of G; a partial overlap is enough. Plan: any MANE Select exon, UTR included. |
  | C1 | CNV | CN = 1 (heterozygous deletion), or CN ≥ 3 with at least one breakpoint inside G. |
  | C2 | CNV | Not eligible: CN = 0, or a duplication that contains all of G. |
  | C3 | CNV | Frequency < 5 % in the non-affected patients of the cohort. |
  | C4 | CNV | Frequency < 5 % in gnomAD-SV v4 (genomes) or gnomAD v4 exome CNV. Plan: gnomAD-SV only. |
  | S1 | SNV | A retained coding or splice consequence, or SpliceAI > 0.2. |
  | S2 | SNV | Frequency < 5 % in the non-affected patients of the cohort and < 5 % in gnomAD. |
  | X1 | Pair | No pair on chromosome X for a male proband. Plan: also `unknown` sex; PAR1 and PAR2 excepted. |

  | # | CNV | SNV position | Trio | Condition | Status (first match) |
  |---|---|---|---|---|---|
  | T1 | Deletion (CN = 1) | Inside the deletion | Any | VAF ≈ 1 | HC: phase proven |
  | T2 | Deletion (CN = 1) | Inside the deletion | Any | VAF lower | HC_CANDIDATE: VAF to check in IGV |
  | T3 | Any | Any | No | — | HC_CANDIDATE: no trio |
  | T4 | Any | Any | Yes | The SNV or the CNV is de novo | HC_CANDIDATE: phase to check in IGV |
  | T5 | Any | Any | Yes | Inherited from different parents | HC: trans proven |
  | T6 | Any | Any | Yes | Inherited from the same parent | Not reported: cis. Plan: dropped. |

## Chosen approach

**Summary:** the ETL applies every rule and rebuilds the eligible pairs in a new per-tenant table at each import; the portal shows them like the RAD-39 compound hets; every CNV frequency of the platform also compares MANE exons.

### etl

- **New table:** `germline__snv_cnv__comphet` (name to confirm), per tenant, one row per eligible SNV × CNV × gene of a proband sequencing (rules P1 to X1), with the status and its rule.
  - **Example row** (synthetic values, column names to confirm): a SNV inside a heterozygous deletion, with a VAF of about 1.

    | part | seq_id | snv_task_id | locus_id | cnv_task_id | cnv_id | symbol | status | status_rule |
    |---|---|---|---|---|---|---|---|---|
    | 3 | 1042 | 2001 | 7514092837461 | 2005 | 88123 | CFTR | HC | T1 |
  - **Layout:** partitioned by `part`, sort key starting with `part`, `seq_id`, distributed by `locus_id` in the SNV colocation group, like `germline__snv__comphet`. The SNV and the CNV routes both read one part and one sequencing through the [prefix index](https://docs.starrocks.io/docs/table_design/indexes/Prefix_index_sort_key/); the join to the SNV occurrences stays local, and the one to the CNV occurrences moves only that run's pairs.
- **Pair rebuild:** in `import_part` phase 5, after the SNV and CNV frequencies, the whole tenant's pairs are rebuilt, like the CNV frequency table. So a re-import replaces its pairs (AC4), and a pair appears or disappears when an import moves a frequency across 5 %.
- **Frequencies (C3, C4, S2):** the `*_not_affected` cohort columns of the proband's experimental strategy (WGS or WXS), which count the patients whose own case marks them `non_affected`; `gnomad_v3_af` for SNVs, `gnomad_af` for CNVs.
- **CNV set:** the slivar set when the sequencing has one, else the DRAGEN set. A CNV with no copy number (`cn` NULL) gets no pair (C1, C2). Breakpoints use the called coordinates (C1).
- **Open-data refresh:** `reannotate_open_data` rebuilds the pairs at its end, since it changes their consequences and exons.
- **Pairing (P1, P2):** the SNV's MANE Select consequence (`snv__consequence.is_mane_select`) against the CNVs of the same sequencing that hit an exon of the gene's MANE Select transcript (`gene_reference_transcript` with `is_mane_select`, `ensembl_exon_by_gene`). That table falls back to the canonical transcript when a gene has no MANE Select; such a gene gets no pair, as P1 already needs a MANE consequence. UTR exons count.
- **SNV rules (S1):** `HIGH` or `MODERATE` VEP impact of the MANE consequence, or SpliceAI > 0.2.
- **chrX (X1):** no chrX pair for a male or `unknown` sex proband, except in PAR1 and PAR2.
- **Status (T1 to T6):** a doubtful case never gets HC.
  - **T1:** `ad_ratio` ≥ 0.9, `zygosity` `HOM`, `ad_total` ≥ 15, and the SNV outside the confidence intervals of the deletion breakpoints (`cipos`, `ciend`). Otherwise T2, also when `ad_ratio` is NULL or `zygosity` is `UNK`.
  - **Trio:** both the SNV and the CNV have a parental origin. The CNV one exists only on the slivar set, so a DRAGEN-only CNV set gives T3.
  - **Uncertain origins** (`AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`): HC_CANDIDATE, phase to check in IGV.
  - **Cis (T6):** dropped, so `status` is `HC` or `HC_CANDIDATE`.
- **Readers:** the portal backend. Additive for the MCP.
- **CNV frequencies (all CNVs, germline and somatic):** two CNVs match when they have the same class, at least 80 % reciprocal overlap and the same set of MANE Select exons; a CNV that hits no MANE exon matches on overlap only. One rule for the cohort frequency tables and the gnomAD-SV match. On QA, the overlap alone marked as common about a third of the CNV × gene units that hit MANE exons.
  - **Readers:** the portal CNV frequency and gnomAD columns and the MCP keep their columns; their values change.

### portal (backend)

- **Fields:** on the germline SNV and CNV occurrence routes, a boolean, the genes with a pair (`{symbol, nb, status}`: partner count and best status, like `comphet_genes`) and a partner filter (like `comphet_of`), from a join to the pair table only when the query uses them. A partner is the other side of the pair: the CNVs of a SNV on the SNV routes, the SNVs of a CNV on the CNV routes. The row lists genes, not partners, so a large deletion stays short.
- **Access (AC5):** unchanged: tenant access check and `can_search_case`.
- **Contract:** additive. Clients regenerated.

### portal (frontend)

- **Display:** in the SNV and CNV tables of a case, a column with the genes, a facet, and a click that lists the partners with the partner filter, like the RAD-39 compound het cell.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new per-tenant pair table (migration), pair rebuild, `import_part` phase 5 chain, `reannotate_open_data`, table mapping, data QA, upgrade note; germline and somatic CNV frequency inserts, gnomAD-SV match of the CNV occurrence inserts and re-annotations | new / modified |
| portal (backend) | germline SNV and CNV occurrence fields and query builders, OpenAPI, TS and Python clients, test DDL and fixtures, local docker DDL | new / modified |
| portal (frontend) | germline SNV and CNV table settings, a new cell, facet config, EN/FR translations | new / modified |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Build the SNV × CNV pairs and their status | etl | Migration (pair table), pair rebuild, rules P1 to X1 and T1 to T6, in `import_part` and `reannotate_open_data`, data QA, unit and integration tests, upgrade note | T1 safeguard question | yes (new table, no reader) |
| 2 | Expose the pairs | portal (backend) | Fields and partner filter on SNV and CNV routes, OpenAPI, clients, test DDL and fixtures, tests | Task 1 | yes (additive) |
| 3 | Labels | portal (frontend) | EN/FR: column, facet, `HC`, `HC_CANDIDATE` and the status reasons, validated by the geneticists | — | yes |
| 4 | UX | portal (frontend) | How the cell shows the genes, partner counts and status in both tables, mockup validated | — | yes |
| 5 | Pairs column, facet and click | portal (frontend) | Column and cell in both tables, boolean facet, click opens a new query with the gene and partner pills | Tasks 2, 3, 4 | yes once 2 is deployed |
| 6 | One CNV matching rule | etl | Same class, 80 % overlap and same MANE exon set in the germline and somatic frequency inserts and gnomAD-SV matches, tests, upgrade note | — | yes (values change, no schema change) |

## Merge and rollout order

1. etl: task 1. Before the deploy, create the pair table in every `<tenant>_tenant` database. Otherwise the pair rebuild fails, and the portal fails on the tenants with no new import.
2. portal backend: task 2, after step 1 in each environment. Otherwise the routes fail on a missing table.
3. portal frontend: task 5 with the labels of task 3, after step 2. Otherwise the tables ask for fields the API does not have.
4. etl: task 6, in any order. After the deploy, run `reannotate_open_data` once, forced. Otherwise loaded CNVs keep their old gnomAD-SV frequency; the cohort frequencies follow at each tenant's next import.

No feature flag. No backfill: each tenant gets the pairs of all its loaded cases at its next import, or at once with the forced run of step 4.

## Test strategy

### etl

- **AC1, AC2:** StarRocks integration tests, one fixture per eligibility rule and per status row.
- **AC1 (frequencies):** an import of another part removes a pair, and a later one brings it back.
- **AC4:** a re-imported SNV or CNV task replaces its pairs; the DRAGEN and slivar sets of one sequencing give each pair once.
- **Task 6:** integration tests on the matching rule, for the cohort frequencies and the gnomAD-SV match.
- **Data QA:** both sides of every pair exist in the tenant's SNV and CNV occurrences of the same sequencing; `status` and the rule in their dictionaries.

### portal (backend)

- **AC3:** integration tests on the SNV and CNV routes: the boolean, the genes with their counts and status, and the partner filter.
- **AC5:** the routes answer 403 to a user without the tenant grant.

### portal (frontend)

- **AC3:** Vitest on the cell and the click; one new Cypress spec on the SNV and CNV tabs of a seeded trio.
- **Task 6:** the Cypress specs that check CNV frequency values on QA may need new values.

### QA (manual)

- **AC1, AC2:** one trio and one solo case on QA with a known deletion, checked by a geneticist in IGV.
- **T1 and X1:** on the same cases, check that DRAGEN calls a SNV inside a deletion `HOM`, and a male SNV in PAR as diploid. Not verified so far.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data | Same tenant access check as the occurrence routes; StarRocks reads run as the user. |
| Genomic formats or data: coordinates, MANE coding exons, read-depth breakpoints | One MANE exon source for the pairs and the CNV frequencies; fixtures pin the exon and breakpoint edges. |
| Clinical rules: a false HC | HC only from T1 and T5; the doubtful T1 cases (low depth, no VAF, SNV near a breakpoint) go to T2; a geneticist checks the QA cases. |
| Traceability: frequencies and open data change over time | The pairs are rebuilt at each import and re-annotation; the stored rule is shown as the status reason. Task 6 changes every CNV frequency once; its upgrade note says so. |

## Frozen scope

### all

- SNV × SNV pairs (RAD-39), CNV × CNV pairs, somatic pairs (somatic CNV frequencies follow task 6).
- ACMG/ClinGen classification of the CNV.
- Kinship check (KING, peddy) and IGV confirmation of de novo calls.
- No change to the Nextflow pipelines.
- The MCP does not describe the pair table: no change to its schema catalog or agent prompts. A separate ticket can add it.

### etl

- No gnomAD v4 exome CNV source.

## Open questions

### story / product

- **T1 safeguard:** a homozygous SNV with a false deletion also has a VAF of about 1, so it passes T1. Should T1 also need a minimum CNV quality, or, in a trio, the parents' genotypes?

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
