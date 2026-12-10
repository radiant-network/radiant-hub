# RAD-605: Detect SNV × CNV compound heterozygotes and classify their phase

## Story

- **Link:** [RAD-605](https://ferlab-crsj.atlassian.net/browse/RAD-605)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branch (all repos):** `feat/rad-605-snv-cnv-comphet`
- **Acceptance criteria** (copied from the story on 2026-12-07; the rules P1 to Q1 and T1 to T6 are below):
  - **AC1:** a pair is listed only if the SNV and the CNV pass every eligibility rule (P1 to Q1).
  - **AC2:** the status of an eligible pair is the first matching row of the status table (T1 to T6).
  - **AC3:** the API returns, for each SNV and CNV occurrence of a pair, its genes, the number of partners and the status, and filters the variants that have a pair and the partners of a variant, each partner with the status and rule of its pair (updated 2026-12-08).
  - **AC4:** a case imported again has its pairs replaced, not added.
  - **AC5:** a user without access to the tenant's cases gets 403.
- **Rules** (copied from the story on 2026-12-07, P1 and P2 updated 2026-12-08; "Plan" marks where this plan differs):

  | # | Applies to | Eligibility rule (all must pass) |
  |---|---|---|
  | P1 | SNV | In gene G: a consequence on a MANE transcript of G (MANE Select or MANE Plus Clinical). |
  | P2 | CNV | Overlaps the coding sequence (CDS) of a MANE transcript of G; a partial overlap is enough. |
  | C1 | CNV | CN = 1 (heterozygous deletion), or CN ≥ 3 with at least one breakpoint inside G. |
  | C2 | CNV | Not eligible: CN = 0, or a duplication that contains all of G. |
  | C3 | CNV | Frequency < 5 % in the non-affected patients of the cohort. |
  | C4 | CNV | Frequency < 5 % in gnomAD-SV v4 (genomes) or gnomAD v4 exome CNV. Plan: gnomAD-SV only. |
  | S1 | SNV | A retained coding or splice consequence, or SpliceAI > 0.2. |
  | S2 | SNV | Frequency < 5 % in the non-affected patients of the cohort and < 5 % in gnomAD. |
  | X1 | Pair | No pair on chromosome X for a male or `unknown` sex proband, except in PAR1 and PAR2. No pair on chromosome Y. A proband with an X-wide loss (45,X) is hemizygous on all of chrX, PARs included. |
  | Q1 | SNV, CNV | Both pass the platform's quality gate: for SNVs the same as the frequencies; for CNVs `filter` PASS (DRAGEN's quality and length filters). |

  | # | CNV | SNV position | Trio | Condition | Status (first match) |
  |---|---|---|---|---|---|
  | T1 | Deletion (CN = 1) | Inside the deletion | Any | VAF ≥ 0.9 | HC: phase proven. Plan: also `HOM`, depth ≥ 15, away from the breakpoints. |
  | T2 | Deletion (CN = 1) | Inside the deletion | Any | VAF < 0.9 | HC_CANDIDATE: VAF to check in IGV |
  | T3 | Any | Any | No | — | HC_CANDIDATE: no trio |
  | T4 | Any | Any | Yes | The SNV or the CNV is de novo | HC_CANDIDATE: phase to check in IGV |
  | T5a | Gain (CN ≥ 3), one breakpoint inside G | Any | Yes | Inherited from different parents | HC_CANDIDATE: gene disruption to check in IGV. Plan: new row. |
  | T5 | Any | Any | Yes | Inherited from different parents | HC: trans proven |
  | T6 | Any | Any | Yes | Inherited from the same parent | Not reported: cis. Plan: dropped. |

## Chosen approach

**Summary:** the ETL loads the CDS coordinates of the Ensembl transcripts, which OpenDataLake already publishes (RAD-625), applies every rule and rebuilds the eligible pairs in a new per-tenant table at each import; the portal API exposes them on the occurrence routes, like the RAD-39 compound hets.

### opendatalake

- **No change:** the `ensembl_cds_v1` contract is done in [RAD-625](https://ferlab-crsj.atlassian.net/browse/RAD-625): one row per CDS segment and transcript, from the same Ensembl GFF3 release as the exon contracts, with the flags of its parent transcript (`is_mane_select`, `is_mane_plus_clinical`).
### etl

- **New open-data table:** the CDS contract, loaded into a shared StarRocks table by `import_open_data`, mapped like the other contracts. Like `mane`, it has no pre-contract table.
- **New table:** `germline__snv_cnv__comphet` (name to confirm), per tenant, one row per eligible SNV × CNV × gene of a proband sequencing (rules P1 to Q1), with the status and its rule.
  - **Example row** (synthetic values, column names to confirm): a SNV inside a heterozygous deletion, with a VAF ≥ 0.9.

    | part | seq_id | snv_task_id | locus_id | cnv_task_id | cnv_id | symbol | status | status_rule |
    |---|---|---|---|---|---|---|---|---|
    | 3 | 1042 | 2001 | 7514092837461 | 2005 | 88123 | CFTR | HC | T1 |
  - **Layout:** partitioned by `part`, sort key starting with `part`, `seq_id`, distributed by `locus_id` in the SNV colocation group, like `germline__snv__comphet`. The SNV and CNV routes read one part and one sequencing through the [prefix index](https://docs.starrocks.io/docs/table_design/indexes/Prefix_index_sort_key/); the join to the SNV occurrences stays local.
- **Pair rebuild:** in `import_part` phase 5, after the SNV and CNV frequencies, the whole tenant's pairs are rebuilt, like the CNV frequency table. So a re-import replaces its pairs (AC4), and a pair appears or disappears when an import moves a frequency across 5 %.
- **Frequencies (C3, C4, S2):** the `*_not_affected` cohort columns of the proband's experimental strategy (WGS or WXS), which count the patients whose own case marks them `non_affected`; `gnomad_v3_af` for SNVs, `gnomad_af` for CNVs. A NULL frequency (absent from gnomAD, or no non-affected patient for the strategy) passes the rule, like 0.
- **CNV set:** the slivar set when the sequencing has one, else the DRAGEN set. A CNV with no copy number (`cn` NULL) gets no pair (C1, C2). Breakpoints use the called coordinates (C1).
- **Gains (C1, T5a):** a gain with one breakpoint inside G stays eligible, so no pair is missed, but never gets HC: it usually leaves a complete copy of G, whereas a gain with both breakpoints inside G can break it (ClinGen gain 2I against 2J/2K, [Riggs 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7313390)). Its trio pairs in trans get T5a; without a trio, or with a de novo side, T3 and T4 already give HC_CANDIDATE.
- **Open-data refresh:** `reannotate_open_data` rebuilds the pairs at its end, since it refreshes the gnomAD, SpliceAI and CDS data that the rules read.
- **Pairing (P1, P2):** the SNV's consequence on a MANE transcript (`snv__consequence.is_mane_select` or `is_mane_plus`) against the CNVs of the same sequencing that overlap a CDS segment of a MANE Select or MANE Plus Clinical transcript of the same gene (the CDS table). One row per gene, even when both transcripts match. The CDS coordinates also hold for a gene with one coding exon, where the Ensembl exon phases cannot tell the coding exon from a UTR-only one ([Ensembl Exon.pm](https://ensembl-hive.readthedocs.io/en/main/perl/Exon_8pm_source.html)). A gene with no MANE transcript gets no pair.
- **SNV rules (S1):** the MANE consequence (`consequences`) holds a retained VEP term, or `spliceai_ds` > 0.2. The retained terms: every HIGH and MODERATE term, plus `splice_region_variant`, `splice_donor_5th_base_variant`, `splice_donor_region_variant` and `splice_polypyrimidine_tract_variant`, which [VEP](https://mart.ensembl.org/info/genome/variation/prediction/predicted_data.html) rates LOW. The geneticists validate the list; a synonymous variant needs SpliceAI.
- **chrX and chrY (X1):** no chrX pair for a male or `unknown` sex proband, except in PAR1 and PAR2: two fixed GRCh38 intervals in the pair rebuild ([Ensembl](https://mart.ensembl.org/info/genome/genebuild/human_PARS.html)), so no slivar is needed. No pair on chrY, whatever the sex: outside the PARs it has one copy, and the reference keeps the PARs on chrX.
  - **X-wide loss:** a proband whose `filter` PASS CN = 1 calls cover at least 90 % of chrX has one chrX (45,X). With one allele, a compound het cannot exist.
- **Quality (Q1):** the SNV passes the quality gate of the frequencies (`gq` ≥ 20, `filter` PASS, `ad_alt` ≥ 3); the CNV is `filter` PASS, as in the CNV cohort frequency. When a later import rejects a CNV, the rebuild removes its pairs.
- **Status (T1 to T6):** a doubtful case never gets HC.
  - **T1:** `ad_ratio` ≥ 0.9, `zygosity` `HOM`, `ad_total` ≥ 15, and the SNV outside the confidence intervals of the deletion breakpoints (`cipos`, `ciend`). Otherwise T2, also when `ad_ratio` is NULL or `zygosity` is `UNK`.
  - **Trio:** both the SNV and the CNV have a parental origin. The CNV one exists only on the slivar set, so a DRAGEN-only CNV set gives T3.
  - **Uncertain origins** (`AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`): HC_CANDIDATE, phase to check in IGV.
  - **Cis (T6):** dropped, so `status` is `HC` or `HC_CANDIDATE`.
- **Readers:** the portal backend. The MCP CI is not affected: the table is new.

### portal (backend)

- **Fields:** on the germline SNV and CNV occurrence routes, a boolean, the genes with a pair (`{symbol, nb, status, status_rule}`: partner count, best status and its rule, like `comphet_genes`) and a partner filter (like `comphet_of`). With the partner filter, each row also returns `pair_status` and `pair_status_rule`, of its pair with the filtered variant. The query joins the pair table only when it uses them.
- **Partner:** the other side of the pair: the CNVs of a SNV on the SNV routes, the SNVs of a CNV on the CNV routes. The row lists genes, not partners, so a large deletion stays short.
- **Access (AC5):** unchanged: tenant access check and `can_search_case`.
- **Contract:** additive. Clients regenerated.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new shared CDS table and its `import_open_data` load, new per-tenant pair table (migration), pair rebuild, `import_part` phase 5 chain, `reannotate_open_data`, table mapping, data QA, upgrade note | new / modified |
| portal (backend) | germline SNV and CNV occurrence fields and query builders, OpenAPI, TS and Python clients, test DDL and fixtures, local docker DDL | new / modified |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the CDS coordinates | opendatalake | Done in [RAD-625](https://ferlab-crsj.atlassian.net/browse/RAD-625): `ensembl_cds_v1` contract | — | done |
| 2 | Build the SNV × CNV pairs and their status | etl | CDS table (mapping of `ensembl_cds_v1`) and its load, migration (pair table), pair rebuild, rules P1 to Q1 and T1 to T6, in `import_part` and `reannotate_open_data`, data QA, unit and integration tests, upgrade note | RAD-625 | yes (new tables, no reader) |
| 3 | Expose the pairs | portal (backend) | Fields and partner filter on SNV and CNV routes, OpenAPI, clients, test DDL and fixtures, tests | Task 2 | yes (additive) |

## Merge and rollout order

1. opendatalake: no merge (RAD-625); a run that publishes `ensembl_cds_v1` in each environment, if not done yet.
2. etl: task 2, after step 1. Before the deploy, create the CDS table in the shared database and the pair table in every `<tenant>_tenant` database, then run `import_open_data` once to fill the CDS table. Otherwise the pair rebuild fails or finds no pair.
3. portal backend: task 3, after step 2 in each environment. Otherwise the routes fail on a missing table.

No feature flag. No backfill: each tenant gets the pairs of all its loaded cases at its next import or weekly re-annotation.

## Test strategy

### etl

- **AC1, AC2:** StarRocks integration tests, one fixture per eligibility rule (for X1: a chrY case, and a female proband with CN = 1 calls on 90 % of chrX) and per status row, including the CNV set rule (slivar, else DRAGEN).
- **AC1 (P1, P2):** a CNV on a UTR-only exon gets no pair; a gene with one coding exon gets its pair; a pair on a MANE Plus Clinical transcript only is listed once per gene.
- **AC1, AC2 (C1, T5a):** in a trio, a gain in trans with both breakpoints in G gets HC (T5); with one breakpoint, HC_CANDIDATE (T5a).
- **AC1 (frequencies):** an import that moves a frequency across 5 % adds or removes a pair; a NULL gnomAD or cohort frequency passes.
- **AC4:** a re-imported SNV or CNV task replaces its pairs, with no duplicates.
- **Data QA:** both sides of each pair exist in the occurrences of the same sequencing; `status` and `status_rule` hold known values.

### portal (backend)

- **AC3:** integration tests on the SNV and CNV routes: the boolean, the genes with their counts, status and rule, and the partner filter with the status and rule of each pair.
- **AC5:** the existing access test of the occurrence routes covers it: the routes do not change.

### QA (manual)

- **AC1, AC2:** one trio and one solo case with a known deletion, checked by a geneticist in IGV.
- **T1, X1:** on the same cases, check that DRAGEN calls a SNV inside a deletion `HOM`, and a male SNV in PAR diploid. The plan relies on both.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data | Same tenant access check as the occurrence routes; StarRocks reads run as the user. |
| Genomic formats or data: coordinates, MANE coding sequence, read-depth breakpoints | One MANE CDS source for all pairs, per transcript; fixtures pin the CDS and breakpoint edges. |
| Clinical rules: a false HC | HC only from T1 and T5, on SNVs and CNVs that pass Q1; the doubtful T1 cases (low depth, no VAF, SNV near a breakpoint) go to T2; a geneticist checks the QA cases. |
| Traceability: frequencies and open data change over time | The pairs are rebuilt at each import and re-annotation; the API returns the rule of each pair. |

## Frozen scope

### all

- SNV × SNV pairs (RAD-39), CNV × CNV pairs, somatic pairs.
- ACMG/ClinGen classification of the CNV.
- A deletion of only the promoter or the UTR of G gets no pair: P2 reads the CDS. A separate ticket can add the regulatory regions.
- Kinship check (KING, peddy, somalier) and IGV confirmation of de novo calls. T5 assumes the declared pedigree is correct: a sample swap or false paternity gives a false HC. A separate ticket can gate T5 on the somalier relatedness of the trio, once its result is loaded.
- No change to the Nextflow pipelines.
- The display of the pairs in the portal (UX, labels, column, facet, partner list): another story, once the UX is defined.
- The MCP does not describe the pair table: no change to its schema catalog or agent prompts. A separate ticket can add it.

### etl

- No gnomAD v4 exome CNV source.
- No rename of `gnomad_v3_af`. The ticket that renames it also updates the pair rebuild.
- No CNV quality threshold stricter than DRAGEN's `filter`. A separate ticket can add one.
- No change to how the SNV and CNV frequencies are computed. Separate tickets: CNV matching on MANE exons; cohort frequencies that count the proband's own parents (in a small tenant, one parent alone reaches 5 % and removes a true pair).

## Open questions

### story / product

- **Edges of G (C1, C2, T5a).** "Inside G" and "contains all of G" need edges: the gene (UTRs and introns included) or its MANE CDS, as P2. With the gene, a breakpoint in an intron counts as inside G.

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
