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

**Summary:** the ETL applies every rule, frequencies included, and stores only the eligible pairs in a new per-tenant table, rebuilt at each import. The portal joins it to the SNV and CNV occurrences, like `comphet_of`, with no rule logic. Every CNV frequency of the platform moves to one rule that also compares MANE exons.

### etl

- **New table:** `germline__snv_cnv__comphet` (name to confirm), per tenant, one row per eligible SNV × CNV × gene of a proband sequencing (rules P1 to X1), with the status and its rule.
  - **Example row** (synthetic values, column names to confirm): a SNV inside a heterozygous deletion, with a VAF of about 1.

    | part | seq_id | snv_task_id | locus_id | cnv_task_id | cnv_id | symbol | status | status_rule |
    |---|---|---|---|---|---|---|---|---|
    | 3 | 1042 | 2001 | 7514092837461 | 2005 | 88123 | CFTR | HC | T1 |
- **Pair rebuild:** in `import_part` phase 5, after the SNV and CNV frequencies, the whole tenant's pairs are rebuilt, like the CNV frequency table. So a re-import replaces its pairs (AC4), and a pair appears or disappears when an import moves a frequency across 5 %.
- **CNV set:** the slivar set when the sequencing has one, else the DRAGEN set.
- **Open-data refresh:** `reannotate_open_data` rebuilds the pairs at its end, since it changes their consequences and exons.
- **Pairing (P1, P2):** the SNV's MANE Select consequence (`snv__consequence.is_mane_select`) against the CNVs of the same sequencing that hit an exon of the gene's MANE Select transcript (`gene_reference_transcript` with `is_mane_select`, `ensembl_exon_by_gene`). That table falls back to the canonical transcript when a gene has no MANE Select; such a gene gets no pair, as P1 already needs a MANE consequence.
- **CNV rules (C1, C2):** `cn` and `type` of the CNV; breakpoints against `ensembl_gene` coordinates.
- **SNV rules (S1):** `vep_impact`, `consequences` and `spliceai_ds` of the MANE consequence.
- **Sex (X1):** `sex` of `staging_sequencing_experiment`.
- **Phase (T1 to T6):** the SNV `ad_ratio`, and the SNV and CNV `parental_origin` (for the CNV, slivar set only).
- **Readers:** the portal backend. Additive for the MCP.
- **CNV frequencies (all CNVs, germline and somatic):** two CNVs match when they have the same class, at least 80 % reciprocal overlap and the same set of MANE Select exons; a CNV that hits no MANE exon matches on overlap only. One rule for the cohort frequency tables and for the gnomAD-SV match of the occurrence inserts and re-annotations, which apply the overlap rule in six places today. On QA, the overlap alone marked as common about a third of the CNV × gene units that hit MANE exons.
  - **Readers:** the portal CNV frequency and gnomAD columns and the MCP keep their columns; their values change.

### portal (backend)

- **Fields:** on the germline SNV and CNV occurrence routes, a boolean, the partners list and a partner filter, from a join to the pair table only when the query uses them, like `comphet_of`. A partner is the other side of the pair: the CNVs of a SNV on the SNV routes, the SNVs of a CNV on the CNV routes.
- **Access (AC5):** unchanged: tenant access check and `can_search_case`.
- **Contract:** additive. Clients regenerated.

### portal (frontend)

- **Display:** in the SNV and CNV tables of a case, a column, a facet and a click like the RAD-39 compound het cell.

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
| 4 | UX | portal (frontend) | How the cell shows several partners and the status in both tables, mockup validated | — | yes |
| 5 | Pairs column, facet and click | portal (frontend) | Column and cell in both tables, boolean facet, click opens a new query with the gene and partner pills | Tasks 2, 3, 4 | yes once 2 is deployed |
| 6 | One CNV matching rule | etl | Same class, 80 % overlap and same MANE exon set in the germline and somatic frequency inserts and gnomAD-SV matches, tests, upgrade note | — | yes (values change, no schema change) |

## Merge and rollout order

1. etl: task 1. Before the deploy, create the pair table in every `<tenant>_tenant` database. An import creates per-tenant tables only for the tenants it loads, so without the migration the pair insert fails, and the portal fails on the tenants with no new import.
2. portal backend: task 2, after step 1 in each environment. Otherwise the routes fail on a missing table.
3. portal frontend: tasks 3 and 4, then 5.
4. etl: task 6, in any order with the others. After the deploy, run `reannotate_open_data` once with a forced re-annotation: the gnomAD-SV columns of loaded CNVs change only then. The cohort frequencies of a tenant use the new rule from its next import.

No feature flag. No backfill: the first import of a tenant after step 1 builds the pairs of all its loaded cases.

## Test strategy

### etl

- **AC1, AC2:** StarRocks integration tests with fixture SNVs and CNVs, one per rule: each eligibility rule rejects one pair; each status row (T1 to T6) gives its status; a male on chrX gives no pair.
- **AC1 (frequencies):** a pair disappears when an import of another part makes its CNV common, and comes back when a later import makes it rare.
- **AC4:** re-import of the SNV task, then of the CNV task, replaces their pairs; a sequencing with the DRAGEN and the slivar sets gives each pair once.
- **CNV frequencies (task 6):** two CNVs with 80 % overlap but different MANE exons count apart, the same exons count together, a CNV with no MANE exon matches on overlap only; the same cases for gnomAD-SV.
- **Data QA:** both sides of every pair exist in the tenant's SNV and CNV occurrences of the same sequencing; `status` and the rule in their dictionaries, kept in sync with the portal facets and labels.

### portal (backend)

- **AC1, AC3:** integration tests: the partner filter returns exactly the partners; the boolean facet counts.
- **AC5:** the routes answer 403 to a user without the tenant grant.

### portal (frontend)

- **AC3:** Vitest on the cell (several partners, both statuses, empty) and on the click. Cypress: one new spec on the SNV and CNV tabs of a seeded trio. The Cypress specs that check CNV frequency values on QA may need new values after task 6.

### QA (manual)

- **AC1, AC2:** one trio and one solo case on QA with a known deletion, checked by a geneticist in IGV.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data | Same tenant access check as the occurrence routes; StarRocks reads run as the user. |
| Genomic formats or data: coordinates, MANE coding exons, read-depth breakpoints | Fixtures pin the MANE exon and breakpoint edges. |
| Clinical rules: a false HC | Each pair stores the rule that set its status; HC only from T1 and T5; the QA case is checked by a geneticist. |
| Traceability: frequencies and open data change over time | The pairs are rebuilt at each import and after each open-data re-annotation, so they follow the current frequencies; the stored rule explains the status. |

## Frozen scope

### all

- SNV × SNV pairs (RAD-39), CNV × CNV pairs, somatic pairs (somatic CNV frequencies follow task 6).
- ACMG/ClinGen classification of the CNV.
- Kinship check (KING, peddy) and IGV confirmation of de novo calls.
- No change to the Nextflow pipelines.
- No change to the MCP prompt.

### etl

- No gnomAD v4 exome CNV source.

## Open questions

### etl

- **Cohort columns for C3 and S2:** the frequency tables split WGS and WXS. Proposal: use the `*_not_affected` columns of the proband's experimental strategy.
- **Cost of the tenant rebuild:** each import rebuilds every pair of the tenant. The frequency and consequence rules are applied first, so few SNVs and CNVs reach the pairing. Proposal: measure on the largest QA tenant; if too slow, rebuild only the imported part and the parts whose pairs cross 5 %.
- **Trio with the DRAGEN CNV set only:** that set has no `parental_origin`. Proposal: treat it as no trio (T3).

### portal (backend)

- **AC5 wording:** access to occurrences is checked per tenant, not per case. Proposal: align the story's AC with that.

### story / product

- **Reviewer:** TBD.
- **VAF limit of T1 / T2:** which `ad_ratio` counts as "≈ 1"? No published limit was found; a false HC costs more than a missed one, so doubtful cases go to T2.
  - **Rule:** an `ad_ratio` limit, `zygosity = HOM`, or both. Proposal: both, with a limit of 0.9. Not verified: DRAGEN genotypes as diploid, so a SNV in a deletion is probably called `HOM`; check on a QA case.
  - **Minimum depth:** in a deletion the depth is halved, and below about 15 reads a limit misclassifies up to 11 % of SNVs. Proposal: `ad_total` ≥ 15, else T2.
  - **No value:** `ad_ratio` NULL or `zygosity` `UNK`. Proposal: T2.
  - **Homozygous SNV with a false deletion:** its VAF is also about 1. Should T1 also need a minimum CNV quality, or, in a trio, the parents' genotypes?
- **Retained SNV consequences (S1):** a VEP impact (`HIGH`, `MODERATE`) or a list of consequences?
- **Uncertain origins:** status for `AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`.
- **UTR exons (P2):** the MANE Select exons include the UTR exons, so a CNV that hits only a UTR exon counts. Confirm, since the story says coding exon. If not, `ensembl_exon_by_gene` has `ensembl_phase` and `ensembl_end_phase` (both -1 for a non-coding exon, per the [Ensembl glossary](https://www.ensembl.org/info/website/glossary.html)), with no new data; not verified that these phases are those of the MANE transcript.
- **Cis pairs (T6):** store them with a third status for QA and audit, or drop them?
- **chrX for males:** keep PAR1 and PAR2 as autosomes? Not verified: how DRAGEN calls PAR in males.
- **gnomAD:** the SNV column is `gnomad_v3_af`, filled from the `gnomad_joint_v1` contract table; which gnomAD release it holds is not verified here. No exome CNV source exists for WXS.
- **"Non atteints":** the ETL counts patients whose own case marks them `non_affected` (default `affected`). Confirm this meaning.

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
