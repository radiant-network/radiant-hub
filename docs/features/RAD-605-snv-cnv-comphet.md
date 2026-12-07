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

**Summary:** the ETL applies every rule and rebuilds the eligible pairs in a new per-tenant table at each import; the portal shows them like the RAD-39 compound hets; every CNV frequency of the platform also compares MANE exons.

### etl

- **New table:** `germline__snv_cnv__comphet` (name to confirm), per tenant, one row per eligible SNV × CNV × gene of a proband sequencing (rules P1 to X1), with the status and its rule.
  - **Example row** (synthetic values, column names to confirm): a SNV inside a heterozygous deletion, with a VAF of about 1.

    | part | seq_id | snv_task_id | locus_id | cnv_task_id | cnv_id | symbol | status | status_rule |
    |---|---|---|---|---|---|---|---|---|
    | 3 | 1042 | 2001 | 7514092837461 | 2005 | 88123 | CFTR | HC | T1 |
  - **Layout:** partitioned by `part`, sort key starting with `part`, `seq_id`, distributed by `locus_id` in the SNV colocation group, like `germline__snv__comphet`. The SNV and the CNV routes both read one part and one sequencing through the [prefix index](https://docs.starrocks.io/docs/table_design/indexes/Prefix_index_sort_key/); the join to the SNV occurrences stays local, and the one to the CNV occurrences moves only that run's pairs.
- **Pair rebuild:** in `import_part` phase 5, after the SNV and CNV frequencies, the whole tenant's pairs are rebuilt, like the CNV frequency table. So a re-import replaces its pairs (AC4), and a pair appears or disappears when an import moves a frequency across 5 %.
- **CNV set:** the slivar set when the sequencing has one, else the DRAGEN set.
- **Open-data refresh:** `reannotate_open_data` rebuilds the pairs at its end, since it changes their consequences and exons.
- **Pairing (P1, P2):** the SNV's MANE Select consequence (`snv__consequence.is_mane_select`) against the CNVs of the same sequencing that hit an exon of the gene's MANE Select transcript (`gene_reference_transcript` with `is_mane_select`, `ensembl_exon_by_gene`). That table falls back to the canonical transcript when a gene has no MANE Select; such a gene gets no pair, as P1 already needs a MANE consequence.
- **Trio (T3 to T6):** not decided yet (see open questions). The CNV parental origin exists only on the slivar set.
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
| 1 | Build the SNV × CNV pairs and their status | etl | Migration (pair table), pair rebuild, rules P1 to X1 and T1 to T6, in `import_part` and `reannotate_open_data`, data QA, unit and integration tests, upgrade note | VAF limit, S1 consequences, uncertain origins, cis pairs, cohort columns | yes (new table, no reader) |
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

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data | Same tenant access check as the occurrence routes; StarRocks reads run as the user. |
| Genomic formats or data: coordinates, MANE coding exons, read-depth breakpoints | One MANE exon source for the pairs and the CNV frequencies; fixtures pin the exon and breakpoint edges. |
| Clinical rules: a false HC | HC only from T1 and T5; the doubtful T1 cases (low depth, no VAF, SNV near a breakpoint) go to T2, per the open questions; a geneticist checks the QA cases. |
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

### etl

- **Cohort columns for C3 and S2:** the frequency tables split WGS and WXS. Proposal: use the `*_not_affected` columns of the proband's experimental strategy.
- **Cost of the tenant rebuild:** each import rebuilds every pair of the tenant. Proposal: measure on the largest QA tenant; if too slow, rebuild only the imported part and the parts whose pairs cross 5 %.
- **No copy number (C1, C2):** `cn` can be NULL. Proposal: no pair.

### portal (backend)

- **AC3 wording:** the row shows the genes, partner counts and status; the partners themselves come with a click. Proposal: align the story's AC with that.
- **AC5 wording:** access to occurrences is checked per tenant, not per case. Proposal: align the story's AC with that.

### story / product

- **VAF limit of T1 / T2:** which `ad_ratio` counts as "≈ 1"? No published limit was found; a false HC costs more than a missed one, so doubtful cases go to T2.
  - **Rule:** an `ad_ratio` limit, `zygosity = HOM`, or both. Proposal: both, with a limit of 0.9. Not verified: DRAGEN genotypes as diploid, so a SNV in a deletion is probably called `HOM`; check on a QA case.
  - **Minimum depth:** in a deletion the depth is halved, and below about 15 reads a limit misclassifies up to 11 % of SNVs. Proposal: `ad_total` ≥ 15, else T2.
  - **No value:** `ad_ratio` NULL or `zygosity` `UNK`. Proposal: T2.
  - **Homozygous SNV with a false deletion:** its VAF is also about 1. Should T1 also need a minimum CNV quality, or, in a trio, the parents' genotypes?
- **CNV breakpoints (C1, T1):** read-depth breakpoints are imprecise, and the occurrence has their confidence intervals (`cipos`, `ciend`). Proposal: C1 uses the called coordinates; for T1, a SNV inside the confidence interval of a deletion breakpoint goes to T2.
- **Retained SNV consequences (S1):** a VEP impact or a list of consequences? Proposal: `HIGH` or `MODERATE` impact, or SpliceAI > 0.2.
- **Trio (T3 to T6):** proposal: a pair is in a trio when both its SNV and its CNV have a parental origin, so a trio with the DRAGEN CNV set only is no trio (T3). The other reading is "mother and father sequenced", from the case's family.
- **Uncertain origins:** status for `AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`. Proposal: HC_CANDIDATE, phase to check in IGV, never HC.
- **Cis pairs (T6):** store them with a third status for QA and audit, or drop them? Proposal: drop them, since the table keeps only relevant pairs.
- **UTR exons (P2):** the MANE Select exons include the UTR exons, so a CNV that hits only a UTR exon counts. Confirm, since the story says coding exon. If not, `ensembl_exon_by_gene` has `ensembl_phase` and `ensembl_end_phase` (both -1 for a non-coding exon, per the [Ensembl glossary](https://www.ensembl.org/info/website/glossary.html)), with no new data; not verified that these phases are those of the MANE transcript.
- **Unknown sex (X1):** a proband with `unknown` sex. Proposal: no chrX pairs, as for a male, since a false HC costs more than a missed pair.
- **chrX for males:** keep PAR1 and PAR2 as autosomes, since a male has two copies there? Proposal: yes. Not verified: how DRAGEN calls PAR in males.
- **gnomAD release for SNVs:** the SNV column is `gnomad_v3_af`, filled from the `gnomad_joint_v1` contract table; which gnomAD release it holds is not verified. Proposal: keep it.
- **"Non atteints":** the ETL counts patients whose own case marks them `non_affected` (default `affected`). Proposal: keep this meaning; confirm.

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
