# RAD-605: Detect SNV × CNV compound heterozygotes and classify their phase

## Story

- **Link:** [RAD-605](https://ferlab-crsj.atlassian.net/browse/RAD-605)
- **Assigned reviewer:** Celine
- **Status:** Approved
- **Branches:** one per task: `feat/rad-626-snv-cnv-ch` (etl, task 2).
- **Acceptance criteria** (copied from the story on 2026-12-07; the rules P1 to Q1 and T0 to T6 are below):
  - **AC1:** a pair is listed only if the SNV and the CNV pass every eligibility rule (P1 to Q1).
  - **AC2:** the status of an eligible pair is the first matching row of the status table (T0 to T6).
  - **AC3:** the API returns, for each SNV and CNV occurrence of a pair, its genes, the number of partners and the status, and filters the variants that have a pair and the partners of a variant, each partner with the status and rule of its pair (updated 2026-12-08).
  - **AC4:** a case imported again has its pairs replaced, not added.
  - **AC5:** a user without access to the tenant's cases gets 403.
- **Rules** (copied from the story on 2026-12-07, P1 and P2 updated 2026-12-08; "Plan" marks where this plan differs):

  | # | Applies to | Eligibility rule (all must pass) |
  |---|---|---|
  | P1 | SNV | In gene G: a consequence on a MANE transcript of G (MANE Select or MANE Plus Clinical). |
  | P2 | CNV | Overlaps the coding sequence (CDS) of a MANE transcript of G; a partial overlap is enough. Plan: overlaps a MANE transcript of G (exons, UTRs, introns) or its promoter (5 kb upstream); off the CDS, T0. |
  | C1 | CNV | CN = 1 (heterozygous deletion), or CN ≥ 3 with at least one breakpoint inside G. |
  | C2 | CNV | Not eligible: CN = 0, or a duplication that contains all of G. |
  | C3 | CNV | Frequency < 5 % in the non-affected patients of the cohort. Plan: two cohort CNVs match on 80 % reciprocal overlap and a shared MANE exon (task 4). |
  | C4 | CNV | Frequency < 5 % in gnomAD-SV v4 (genomes) or gnomAD v4 exome CNV. Plan: gnomAD-SV only. |
  | S1 | SNV | A retained coding or splice consequence, or SpliceAI > 0.2. |
  | S2 | SNV | Frequency < 5 % in the non-affected patients of the cohort and < 5 % in gnomAD. |
  | X1 | Pair | No pair on chromosome X for a male or `unknown` sex proband, except in PAR1 and PAR2. No pair on chromosome Y. A proband with an X-wide loss (45,X) is hemizygous on all of chrX, PARs included. |
  | Q1 | SNV, CNV | Both pass the platform's quality gate: for SNVs the same as the frequencies; for CNVs `filter` PASS (DRAGEN's quality and length filters). |

  | # | CNV | SNV position | Trio | Condition | Status (first match) |
  |---|---|---|---|---|---|
  | T0 | Off the MANE CDS of G (promoter, UTR or intron only) | Any | Any | — | HC_CANDIDATE: non-coding CNV, effect to check. Plan: new row. |
  | T1 | Deletion (CN = 1) | Inside the deletion | Any | VAF ≥ 0.9 | HC: phase proven. Plan: also `HOM`, depth ≥ 15, away from the breakpoints. |
  | T2 | Deletion (CN = 1) | Inside the deletion | Any | VAF < 0.9 | HC_CANDIDATE: VAF to check in IGV |
  | T3 | Any | Any | No | — | HC_CANDIDATE: no trio |
  | T4 | Any | Any | Yes | The SNV or the CNV is de novo | HC_CANDIDATE: phase to check in IGV |
  | T5a | Gain (CN ≥ 3), one breakpoint inside G | Any | Yes | Inherited from different parents | HC_CANDIDATE: gene disruption to check in IGV. Plan: new row. |
  | T5 | Any | Any | Yes | Inherited from different parents | HC: trans proven |
  | T6 | Any | Any | Yes | Inherited from the same parent | Not reported: cis. Plan: left out of the pair table, kept in the pair view. |

## Chosen approach

**Summary:** the ETL loads the CDS coordinates (RAD-625) and the spans of the MANE transcripts, which OpenDataLake already publishes, applies every rule and rebuilds the eligible pairs in a new per-tenant table at each import; the portal API exposes them on the occurrence routes, like the RAD-39 compound hets.

### opendatalake

- **No change:** the `ensembl_cds_v1` contract is done in [RAD-625](https://ferlab-crsj.atlassian.net/browse/RAD-625): one row per CDS segment and transcript, from the same Ensembl GFF3 release as the exon contracts, with the flags of its parent transcript (`is_mane_select`, `is_mane_plus_clinical`).
### etl

- **New open-data tables:** `ensembl_cds` and `ensembl_mane_transcript`, the MANE Select and MANE Plus Clinical rows of `ensembl_cds_v1` and `ensembl_transcript_v1` (`chromosome`, `start`, `end`, `strand`, gene, transcript, flags), each loaded into a shared StarRocks table by `import_open_data`, mapped like the other contracts. Like `mane`, neither has a pre-contract table. `ensembl_mane_transcript` is also reloaded when `ensembl_cds` moves (same Ensembl release).
- **New table:** `germline__snv_cnv__comphet`, per tenant, one row per eligible SNV × CNV × gene of a proband in a case (rules P1 to Q1), with the status and its rule. A sequencing that is the proband of several cases gets the pairs of each case: a pair never mixes the tasks of two cases. The table has no `case_id`, so a reader filters on the task ids.
  - **Example row** (synthetic values): a SNV inside a heterozygous deletion, with a VAF ≥ 0.9.

    | part | seq_id | snv_task_id | locus_id | cnv_task_id | cnv_id | symbol | status | status_rule |
    |---|---|---|---|---|---|---|---|---|
    | 3 | 1042 | 2001 | 7514092837461 | 2005 | 88123 | CFTR | HC | T1 |
  - **Layout:** partitioned by `part`, sort key starting with `part`, `seq_id`, distributed by `locus_id` in the SNV colocation group, like `germline__snv__comphet`. The SNV and CNV routes read one part and one sequencing through the [prefix index](https://docs.starrocks.io/docs/table_design/indexes/Prefix_index_sort_key/); the join to the SNV occurrences stays local.
- **Rule views:** three per-tenant views hold the rules, each read by the next, with one CTE per rule step, so a step can be queried to see why a pair is there or not:
  - `germline__snv_cnv__comphet_snv`: the SNV sides per gene, with the region of G (P1, S1, S2, Q1, X1);
  - `germline__snv_cnv__comphet_cnv`: the CNV sides per gene (P2, C1 to C4, Q1, X1). A CNV is only checked against the genes of the SNV sides of its case and sequencing;
  - `germline__snv_cnv__comphet_pair`: each pair with its status rule (T0 to T6), its `tenant_code`, `case_id` and `gene_id`. It keeps the cis pairs (T6), for tracking.
  - `CREATE VIEW IF NOT EXISTS` keeps an old definition: a rule change drops and recreates the three views in a migration.
- **Pair rebuild:** one `INSERT OVERWRITE` copies the pair view of the tenant's cases, without T6, as a StarRocks async task (no reader sees a part of the pairs). It is the last StarRocks write of `import_part` phase 5, after both CNV groups, also when they are skipped (a part with only SNVs changes pairs too). It covers the whole tenant, like the CNV frequency table. So a re-import replaces its pairs (AC4), a deleted task loses them, and a pair appears or disappears when an import moves a frequency across 5 %.
  - While `ensembl_mane_transcript` is empty, no pair is found; while only `ensembl_cds` is empty, every pair is T0. The task stays green.
- **Frequencies (C3, C4, S2):** the `*_not_affected` cohort columns of the proband's experimental strategy (WGS or WXS), which count the patients whose own case marks them `non_affected`; `gnomad_v3_af` for SNVs, `gnomad_af` for CNVs. A NULL frequency (absent from gnomAD, or no non-affected patient for the strategy) passes the rule, like 0.
- **CNV cohort matching (C3), task 4:** until it ships, the pairs read the current match (80 % reciprocal overlap only), so a cohort frequency can be higher than this rule gives: a missing pair, never a false HC. `germline_cnv_variant_frequency` keeps one row per `cnv_id`, but two CNVs now match when they overlap ≥ 80 % of each length (unchanged) **and** share at least one exon of a MANE Select or MANE Plus Clinical transcript, of any gene. A CNV that hits no MANE exon (promoter, intron, intergenic) matches on the overlap alone. The MANE exons: `ensembl_exon_by_gene` (already loaded) whose `transcript_ids` hold a transcript of the MANE transcript table. Each interval's MANE exon ids are computed once; the match keeps the hash join on the bins and adds the shared-id check. The gnomAD-SV match (C4) is unchanged: overlap only.
  - **Effect on the portal:** the columns stay; the cohort frequencies of the CNVs change for every tenant at its next import. No contract change.
- **CNV set:** per case, the slivar set (the CNV annotation task) when the proband has one, else the DRAGEN set; the latest task when there are several. Breakpoints use the called coordinates (C1).
- **Edges of G (C1, C2, T5a):** the region of P2, merged per gene: from 5 kb upstream of the start to the end of its MANE transcripts. A breakpoint in an intron, a UTR or the promoter window is inside G; a gain contains all of G only when it covers the whole region.
- **Gains (C1, T5a):** a gain with one breakpoint inside G stays eligible, so no pair is missed, but never gets HC: it usually leaves a complete copy of G, whereas a gain with both breakpoints inside G can break it (ClinGen gain 2I against 2J/2K, [Riggs 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7313390)). Its trio pairs in trans get T5a; without a trio, or with a de novo side, T3 and T4 already give HC_CANDIDATE.
- **Open-data refresh:** `reannotate_open_data` rebuilds the pairs of each tenant at its end, after the CNV occurrences. Its gate opens when `ensembl_cds` or `ensembl_transcript` moves, with any other branch (the pairs read what they rebuild), and with `recompute_frequencies`. Task 4 adds the recompute of the germline CNV cohort frequency (it reads the MANE exons).
- **Pairing (P1, P2):** the SNV's consequence on a MANE transcript (`snv__consequence.is_mane_select` or `is_mane_plus`) against the CNVs of the same sequencing that overlap the MANE region of the same gene: the span of a MANE Select or MANE Plus Clinical transcript (exons, UTRs, introns), extended 5 kb upstream of its start, strand-aware (`start - 5000` on `+`, `end + 5000` on `-`). 5 kb is VEP's default `upstream_gene_variant` distance ([VEP options](https://www.ensembl.org/info/docs/tools/vep/script/vep_options.html), `--distance`). One row per gene, even when both transcripts match. A gene with no MANE transcript gets no pair.
- **CDS overlap (T0):** a pair whose CNV overlaps no CDS segment of a MANE transcript of G (the CDS table) gets T0. The CDS coordinates also hold for a gene with one coding exon, where the Ensembl exon phases cannot tell the coding exon from a UTR-only one ([Ensembl Exon.pm](https://ensembl-hive.readthedocs.io/en/main/perl/Exon_8pm_source.html)).
- **SNV rules (S1):** the MANE consequence (`consequences`) holds a retained VEP term, or `spliceai_ds` > 0.2. The retained terms: every HIGH and MODERATE term, plus `splice_region_variant`, `splice_donor_5th_base_variant`, `splice_donor_region_variant` and `splice_polypyrimidine_tract_variant`, which [VEP](https://mart.ensembl.org/info/genome/variation/prediction/predicted_data.html) rates LOW. A synonymous variant needs SpliceAI.
- **chrX and chrY (X1):** no chrX pair for a male or `unknown` sex proband, except in PAR1 and PAR2: two fixed GRCh38 intervals in the pair rebuild ([Ensembl](https://mart.ensembl.org/info/genome/genebuild/human_PARS.html)), so no slivar is needed. No pair on chrY, whatever the sex: outside the PARs it has one copy, and the reference keeps the PARs on chrX.
  - **X-wide loss:** a proband whose `filter` PASS CN = 1 calls cover at least 90 % of chrX has one chrX (45,X). With one allele, a compound het cannot exist.
- **Quality (Q1):** the SNV passes the quality gate of the frequencies (`gq` ≥ 20, `filter` PASS, `ad_alt` ≥ 3); the CNV is `filter` PASS, as in the CNV cohort frequency. When a later import rejects a CNV, the rebuild removes its pairs.
- **Status (T0 to T6):** a doubtful case never gets HC.
  - **T0:** a CNV off the MANE CDS (promoter, UTR or intron only) rarely removes the protein: HC_CANDIDATE, before the other rows.
  - **T1:** `ad_ratio` ≥ 0.9, `zygosity` `HOM`, `ad_total` ≥ 15, and the SNV outside the confidence intervals of the deletion breakpoints (`cipos`, `ciend`). Otherwise T2, also when `ad_ratio` is NULL or `zygosity` is `UNK`.
  - **Trio:** both the SNV and the CNV have a parental origin. The CNV one exists only on the slivar set, so a DRAGEN-only CNV set gives T3.
  - **Uncertain origins** (`AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN`, `BOTH`): HC_CANDIDATE, phase to check in IGV.
  - **Cis (T6):** left out of the table, so `status` is `HC` or `HC_CANDIDATE`; the pair view keeps it.
- **Readers:** the portal backend. The MCP CI is not affected: the pair table and views are new, and the frequency table keeps its schema.

### portal (backend)

- **Fields:** on the germline SNV and CNV occurrence routes, a boolean, the genes with a pair (`{symbol, nb, status, status_rule}`: partner count, best status and its rule, like `comphet_genes`) and a partner filter (like `comphet_of`). With the partner filter, each row also returns `pair_status` and `pair_status_rule`, of its pair with the filtered variant. The query joins the pair table only when it uses them.
- **Partner:** the other side of the pair: the CNVs of a SNV on the SNV routes, the SNVs of a CNV on the CNV routes. The row lists genes, not partners, so a large deletion stays short.
- **Access (AC5):** unchanged: tenant access check and `can_search_case`.
- **Contract:** additive. Clients regenerated.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new shared CDS and MANE transcript tables and their `import_open_data` load, new per-tenant pair table and rule views (migration), pair rebuild, `import_part` phase 5 chain, `reannotate_open_data`, table mapping, data QA, upgrade note; CNV cohort frequency matching (task 4) | new / modified |
| portal (backend) | germline SNV and CNV occurrence fields and query builders, OpenAPI, TS and Python clients, test DDL and fixtures, local docker DDL | new / modified |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the CDS coordinates | opendatalake | Done in [RAD-625](https://ferlab-crsj.atlassian.net/browse/RAD-625): `ensembl_cds_v1` contract | — | done |
| 2 | Build the SNV × CNV pairs and their status | etl | [RAD-626](https://ferlab-crsj.atlassian.net/browse/RAD-626): CDS table (mapping of `ensembl_cds_v1`), MANE transcript table (from `ensembl_transcript_v1`) and their load, migration (pair table, rule views), pair rebuild, rules P1 to Q1 and T0 to T6, in `import_part` and `reannotate_open_data`, data QA, unit and integration tests, upgrade note | RAD-625 | yes (new tables and views) |
| 3 | Expose the pairs | portal (backend) | [RAD-627](https://ferlab-crsj.atlassian.net/browse/RAD-627): fields and partner filter on SNV and CNV routes, OpenAPI, clients, test DDL and fixtures, tests | Task 2 | yes (additive) |
| 4 | Match cohort CNVs on a shared MANE exon (C3) | etl | [RAD-679](https://ferlab-crsj.atlassian.net/browse/RAD-679): CNV cohort frequency matching, its recompute in `reannotate_open_data`, tests | Task 2 (MANE transcript table) | yes (the CNV cohort frequency values change, not its schema) |

## Merge and rollout order

1. opendatalake: no merge (RAD-625); a run that publishes `ensembl_cds_v1` in each environment, if not done yet.
2. etl: task 2, after step 1. Before the deploy, create the CDS and MANE transcript tables in the shared database, and the pair table and its three rule views in every `<tenant>_tenant` database; after it, run `import_open_data` once to fill the two shared tables. Otherwise the pair rebuild fails or finds no pair.
3. portal backend: task 3, after step 2 in each environment. Otherwise the routes fail on a missing table.
4. etl: task 4, after step 2. The CNV cohort frequencies, then the pairs, change at each tenant's next import or re-annotation.

No feature flag. No backfill: each tenant gets the pairs of all its loaded cases at its next import or weekly re-annotation.

## Test strategy

### etl

- **AC1, AC2:** StarRocks integration tests, one fixture per eligibility rule (for X1: a chrY case, and a female proband with CN = 1 calls on 90 % of chrX) and per status row, including the CNV set rule (slivar, else DRAGEN), a WXS proband (its WXS frequencies) and a sequencing that is the proband of two cases. The pair view shows a cis pair (T6) that the table leaves out.
- **AC1, AC2 (P1, P2, T0):** a CNV on a UTR-only exon, an intron only, or within 5 kb upstream of the MANE transcript start (strand `+` and `-`) gets a T0 pair; at 5 kb + 1 base, no pair; a CNV on the CDS of a gene with one coding exon is not T0; a pair on a MANE Plus Clinical transcript only is listed once per gene.
- **AC1, AC2 (C1, C2, T5a):** in a trio, a gain in trans with both breakpoints in G gets HC (T5); with one breakpoint, HC_CANDIDATE (T5a); a breakpoint in an intron or in the promoter window counts as inside G; a gain that covers the whole region of G gets no pair.
- **AC1 (frequencies):** an import that moves a frequency across 5 % adds or removes a pair; a NULL gnomAD or cohort frequency passes.
- **AC1 (C3 matching, task 4):** two cohort CNVs with 80 % overlap and a shared MANE exon match; with 80 % overlap and no shared MANE exon (one hits a MANE exon, the other not), they do not; two CNVs that hit no MANE exon match on the overlap alone; a gnomAD-SV match ignores the exons.
- **AC4:** a re-imported SNV or CNV task replaces its pairs, with no duplicates; a task flagged deleted, or a CNV that a re-import rejects, loses its pairs.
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
| Genomic formats or data: coordinates, MANE coding sequence, read-depth breakpoints | MANE transcripts and CDS from the same Ensembl GFF3 release, per transcript; fixtures pin the promoter, CDS and breakpoint edges. |
| Clinical rules: a false HC | HC only from T1 and T5, on a CNV that overlaps the MANE CDS (else T0) and on calls that pass Q1; the doubtful T1 cases (low depth, no VAF, SNV near a breakpoint) go to T2; a geneticist checks the QA cases. |
| Traceability: frequencies and open data change over time | The pairs are rebuilt at each import and re-annotation; the API returns the rule of each pair. |

## Frozen scope

### all

- SNV × SNV pairs (RAD-39), CNV × CNV pairs, somatic pairs.
- ACMG/ClinGen classification of the CNV.
- Regulatory regions other than the 5 kb promoter window (enhancers, Ensembl Regulatory Build).
- Kinship check (KING, peddy, somalier) and IGV confirmation of de novo calls. T5 assumes the declared pedigree is correct: a sample swap or false paternity gives a false HC. A separate ticket can gate T5 on the somalier relatedness of the trio, once its result is loaded.
- No change to the Nextflow pipelines.
- The display of the pairs in the portal (UX, labels, column, facet, partner list): another story, once the UX is defined.
- The MCP does not describe the pair table: no change to its schema catalog or agent prompts. A separate ticket can add it.

### etl

- No gnomAD v4 exome CNV source.
- No rename of `gnomad_v3_af`. The ticket that renames it also updates the pair rebuild.
- No CNV quality threshold stricter than DRAGEN's `filter`. A separate ticket can add one.
- No change to the SNV frequencies, to the somatic CNV frequency or to the gnomAD-SV match. Separate ticket: cohort frequencies that count the proband's own parents (in a small tenant, one parent alone reaches 5 % and removes a true pair).

## Open questions

None in the plan. The geneticist questions are in the appendix.

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| 2026-12-16 | P2 extended from the MANE CDS to the MANE transcript and a 5 kb promoter; new row T0 (HC_CANDIDATE off the CDS) | — | Pending: Celine |
| 2026-12-16 | CNV cohort frequency: match on 80 % reciprocal overlap and a shared MANE exon (overlap alone without a MANE exon hit); values change in the portal | [RAD-679](https://ferlab-crsj.atlassian.net/browse/RAD-679) (task 4) | Pending: Celine |

## Appendix: biology review

The biology decisions of this plan, one per section, then three found on real data (§14 to §16); an open decision ends with a question for the geneticist. The rule ids are those of the Story section. Reference genome: GRCh38.

### 1. Pair on MANE transcripts, CNV on the transcript or its promoter (P1, P2, T0)

- **Decision:**
  - SNV: a consequence on a MANE Select or MANE Plus Clinical transcript of G.
  - CNV: overlaps one of these transcripts (exons, UTRs, introns) or its promoter, 5 kb upstream of its start. A partial overlap is enough.
  - A CNV off the MANE CDS (promoter, UTR or intron only): pair, at most HC_CANDIDATE (T0).
  - A gene with no MANE transcript: no pair. One pair per gene.
- **Why 5 kb:** VEP's default `upstream_gene_variant` distance ([VEP options](https://www.ensembl.org/info/docs/tools/vep/script/vep_options.html), `--distance`).
- **Why the CDS for T0, not the exons:** in a gene with one coding exon, the Ensembl exon phases cannot tell the coding exon from a UTR-only exon ([Ensembl Exon.pm](https://ensembl-hive.readthedocs.io/en/main/perl/Exon_8pm_source.html)).

> [!NOTE]
> **Answered 2026-12-16:** a CNV that removes only the promoter, the UTRs or an intron of G also pairs, as HC_CANDIDATE. MANE Select plus MANE Plus Clinical is the right set of transcripts.

### 2. Copy numbers that can pair (C1, C2)

- **Decision:**

  | Copy number | Position against G | Eligible |
  |---|---|---|
  | CN = 0 | any | no |
  | CN = 1 | overlaps a MANE transcript or its promoter | yes |
  | CN ≥ 3 | one or two breakpoints in G | yes |
  | CN ≥ 3 | contains all of G | no |

  Breakpoints: the called coordinates of the CNV.
- **Why CN = 0 is out:** both copies are already lost, so there is no second allele for a SNV.
- **Why a gain that contains all of G is out:** in the ClinGen gain scoring, a haploinsufficient gene fully contained in a gain scores 0 (2H). Breakpoints inside the gene are scored as a possible loss of function (2I). Riggs et al. 2020, Supplementary Material 1: "A full extra copy of a haploinsufficient gene should not be presumed to be disease-causing unless it is specifically known to also be associated with a triplosensitive disorder", and "duplications with breakpoints entirely within a gene and not involving terminal exons can be deleterious because they can disrupt the reading frame or splicing" ([paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC7313390), [supplement](https://static-content.springer.com/esm/art%3A10.1038%2Fs41436-019-0686-8/MediaObjects/41436_2019_686_MOESM2_ESM.docx), [ClinGen CNV calculator](https://cnvcalc.clinicalgenome.org/cnvcalc/cnv-gain)).
### 3. A gain with one breakpoint in G never gets HC (T5a)

- **Decision:**
  - One breakpoint in G: eligible, but a trio pair in trans gets HC_CANDIDATE (gene disruption to check in IGV).
  - Both breakpoints in G: a trio pair in trans can get HC (T5).
- **Why:** a gain with one breakpoint in G usually leaves a complete copy of G. A gain with both breakpoints in G can break it: ClinGen gain criteria 2I against 2J/2K ([Riggs et al. 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7313390)). Riggs 2020, [Supplementary Material 1](https://static-content.springer.com/esm/art%3A10.1038%2Fs41436-019-0686-8/MediaObjects/41436_2019_686_MOESM2_ESM.docx): "Partial-gene duplications including terminal coding exons, i.e., either the first or last exons, of any type of gene are also often not deleterious because functional gene structure may be preserved."

> [!IMPORTANT]
> **Question for the geneticist:** is HC_CANDIDATE the right status for a gain in trans with one breakpoint in G, and HC the right status for a gain in trans with both breakpoints in G?

### 4. Both variants under 5 % in the cohort and in gnomAD (C3, C4, S2)

- **Decision:**
  - Cohort: < 5 % in the non-affected patients of the proband's experimental strategy (WGS or WXS).
  - gnomAD: < 5 %. SNV: gnomAD. CNV: gnomAD-SV only (no gnomAD v4 exome CNV source).
  - A missing frequency passes, like 0.
  - The pairs are rebuilt at each import and at each gnomAD or SpliceAI refresh.
- **Why:** a compound het causes a recessive disease, which is rare. A common variant on either side is unlikely to explain it.
- **Known limit (separate ticket):** the cohort count includes the proband's parents. In a small tenant, one carrier parent alone can reach 5 % and remove a true pair.

> [!IMPORTANT]
> **Question for the geneticist:** is 5 % the right cut-off, for both SNV and CNV? We treat a missing gnomAD frequency as 0, so the variant passes: is that right? How urgent is it to remove the proband's parents from the cohort count?

### 5. CNV frequency: two CNVs match by overlap and a shared MANE exon (C3, C4)

- **Decision:**
  - Cohort (C3): same chromosome, same class (gains together, losses together), overlap ≥ 80 % of each length, **and** at least one shared exon of a MANE Select or MANE Plus Clinical transcript, of any gene.
  - A CNV that hits no MANE exon (promoter, intron, intergenic): overlap alone.
  - gnomAD-SV (C4): overlap alone, as today. Several matches: the highest frequency is kept.
  - Cohort count: patients with a PASS CNV that matches, over the patients with any CNV call.
  - Ignored: the copy number. CN = 0 and CN = 1 are both losses, and the gains (GAIN, GAINLOH) match together. Same for gnomAD-SV (DEL, DUP).
  - The CNV frequency shown in the portal follows the same rule.
- **Why not exact breakpoints:** two samples rarely give the same breakpoints.
- **Why CN = 0 and CN = 1 match:** a homozygous and a heterozygous deletion of the same region are usually the same deletion allele, seen in two copies or one.
- **Until task 4 ships:** the cohort match is the overlap alone, so a cohort frequency can be higher than this rule gives: a missing pair, never a false HC.
- **Consequences of the rule:**
  - Two similar deletions do not match when only one of them removes a MANE exon.
  - A small deletion inside a large one still does not match: the small one covers less than 80 % of the large one.

> [!NOTE]
> **Answered 2026-12-16:** two cohort CNVs are the same when they overlap ≥ 80 % reciprocally and share at least one MANE exon. gnomAD-SV keeps the overlap alone. Built in task 4 ([RAD-679](https://ferlab-crsj.atlassian.net/browse/RAD-679)).

> [!IMPORTANT]
> **Still open for the geneticist:** must CN = 0 and CN = 1 count as the same event? Is 80 % reciprocal overlap a good threshold for gnomAD-SV?

### 6. The SNV needs a retained VEP term or a SpliceAI score (S1)

- **Decision:**
  - The consequence on the MANE transcript has a retained [VEP](https://mart.ensembl.org/info/genome/variation/prediction/predicted_data.html) term, or a SpliceAI delta score > 0.2.
  - Retained: every HIGH and MODERATE term, plus four LOW splice terms: `splice_region_variant`, `splice_donor_5th_base_variant`, `splice_donor_region_variant`, `splice_polypyrimidine_tract_variant`.
  - A synonymous variant passes only with SpliceAI.
- **Why:** the SNV must plausibly knock out its allele. The splice terms and SpliceAI catch the splice effects that the impact alone misses.

### 7. Sex chromosomes: no pair where the proband has one copy (X1)

- **Decision:**
  - Male or unknown sex: no chrX pair, except in PAR1 and PAR2 (fixed GRCh38 intervals from [Ensembl](https://mart.ensembl.org/info/genome/genebuild/human_PARS.html)).
  - No pair on chrY, any sex: the reference keeps the PARs on chrX.
  - 45,X: PASS CN = 1 calls cover ≥ 90 % of chrX. No chrX pair, PARs included.

  | Proband | chrX PARs | Rest of chrX | chrY |
  |---|---|---|---|
  | Female | pairs | pairs | none |
  | Male or unknown | pairs | none | none |
  | 45,X | none | none | none |
- **Why:** a compound het needs two copies of the gene. A male has one chrX outside the PARs, and a 45,X proband has one copy of every chrX gene, PARs included.
- **To check in QA:** DRAGEN calls a SNV in a male PAR as diploid.

> [!IMPORTANT]
> **Question for the geneticist:** is it correct to treat unknown sex like male? Is 90 % of chrX at CN = 1 a sound sign of 45,X?

### 8. Both calls pass the quality gate (Q1)

- **Decision:**

  | Call | Gate |
  |---|---|
  | SNV | GQ ≥ 20, PASS, alt reads ≥ 3 (the gate of the SNV frequencies) |
  | CNV | PASS only (the gate of the CNV frequencies) |

  No stricter CNV threshold in this story.
- **Why:** the same gate as the frequencies, so a call that does not count in the cohort does not pair either.

### 9. CNV source: slivar when it exists, DRAGEN otherwise

- **Decision:**
  - Use the slivar CNV set when the sequencing has one, else the DRAGEN set.
  - Only slivar gives the parental origin of a CNV. With a DRAGEN-only CNV set, the pair has no trio phase: T3, HC_CANDIDATE.
- **When it happens:** only when the CNV post-processing pipeline excludes or has not yet run the case (for example a member with a non-DRAGEN alignment, or mixed experimental strategies). The result is never a false HC, so no geneticist question.

### 10. Status: the first matching row wins (T0 to T6)

- **Decision:**

  | # | Condition | Status |
  |---|---|---|
  | T0 | CNV off the MANE CDS (promoter, UTR or intron only) | HC_CANDIDATE: effect in IGV |
  | T1 | Deletion CN = 1, SNV inside, VAF ≥ 0.9, HOM, depth ≥ 15, away from the breakpoints | HC |
  | T2 | Deletion CN = 1, SNV inside, any other case | HC_CANDIDATE: VAF in IGV |
  | T3 | No trio phase for both variants | HC_CANDIDATE: no trio |
  | T4 | Trio: the SNV or the CNV is de novo, or its origin is uncertain | HC_CANDIDATE: phase in IGV |
  | T5a | Trio, in trans, gain with one breakpoint in G | HC_CANDIDATE: disruption in IGV |
  | T5 | Trio, inherited from different parents (in trans) | HC |
  | T6 | Trio, inherited from the same parent (in cis) | not reported (pair view only) |

  A doubtful case never gets HC. HC comes only from T1 and T5.

### 11. HC without a trio: a HOM SNV inside a deletion (T1, T2)

- **Decision:**
  - HC only if: VAF ≥ 0.9, zygosity HOM, depth ≥ 15 reads, and the SNV outside the confidence intervals of the breakpoints.
  - Otherwise T2, also when the VAF is missing or the zygosity is unknown.
- **Why:** a SNV that looks homozygous inside a heterozygous deletion sits on the only copy left, so the reads alone prove the compound het. Low depth, no VAF or a SNV near a breakpoint is a doubtful case.
- **Why VAF ≥ 0.9 and not VAF = 1:** a SNV on a single copy still shows a few reference reads. Data of 2026-12-16, SNVs that pass the filter with depth ≥ 15:

  | Group | Count | VAF = 1 | 0.9 ≤ VAF < 1 | 0.8 ≤ VAF < 0.9 | VAF < 0.8 |
  |---|---|---|---|---|---|
  | HOM inside a CN = 1 deletion (the T1 group) | 54,624 | 88.9 % | 5.8 % | 2.6 % | 2.6 % |
  | Haploid call (male chrX or chrY) | 302,270 | 86.2 % | 8.9 % | 2.7 % | 2.1 % |

  VAF = 1 would move 5.8 % of the T1 group to T2. A cut-off of 0.8 would give HC to only 2.6 % more. The HOM zygosity condition already excludes the het calls.
- **To check in QA:** DRAGEN calls a SNV inside a deletion as HOM.

> [!IMPORTANT]
> **Question for the geneticist:** T1 comes before the trio rows, so it also gives HC to a solo case. Is that acceptable? Are depth ≥ 15 and VAF ≥ 0.9 the right thresholds? Is the confidence interval of the breakpoints a sufficient margin?

### 12. Trio phase: trans is HC, any doubt is a candidate (T3 to T6)

- **Decision:**
  - Trio phase only when both the SNV and the CNV have a parental origin.
  - `AMBIGUOUS`, `POSSIBLE_*`, `UNKNOWN` or `BOTH`: HC_CANDIDATE, phase to check in IGV.
  - Cis pairs: not reported (kept in the pair view, for tracking).
- **Why cis is out:** both hits on one allele leave the other copy intact.
- **Assumption:** T5 trusts the declared pedigree. A sample swap or false paternity gives a false HC. No kinship check in this story.

### 13. Where G begins and ends (C1, C2, T5a)

- **Decision:** the edges of G are those of P2 (§1): its MANE Select and MANE Plus Clinical transcripts (exons, UTRs, introns) and the 5 kb upstream of their start, merged into one region per gene.
  - A breakpoint in an intron, a UTR or the promoter window is inside G.
  - A gain contains all of G only when it covers the whole region.

> [!NOTE]
> **Answered 2026-12-16:** same edges as P2 (§1).

### 14. A HOM SNV pairs with any CNV of its gene (S1, T3 to T6)

- **Today:** outside T1 and T2, the zygosity of the SNV is not tested. A HOM SNV pairs with any eligible CNV of its gene.
- **Seen in real data:** half of the pairs of a first run, most of them in hard-to-map regions (KIR, HLA), some at low depth.
- **Biology:** a HOM SNV is already biallelic. Outside a CN = 1 deletion (the T1 sign), the CNV adds no second hit, so these pairs are likely noise.

> [!IMPORTANT]
> **Question for the geneticist:** keep a HOM SNV only inside a CN = 1 deletion (T1, T2), and drop its other pairs?

### 15. A HET SNV inside a deletion (T2)

- **Today:** a SNV inside a CN = 1 deletion that fails T1 gets T2, HET included.
- **Seen in real data:** a HET SNV with a VAF near 0.5 inside a CN = 1 deletion.
- **Biology:** a real heterozygous deletion leaves one copy, so a SNV inside it cannot be heterozygous. A HET call there points to an artifact: a false deletion or a mapping problem.

> [!IMPORTANT]
> **Question for the geneticist:** drop these pairs, or keep them with a flag that marks a likely artifact?

### 16. No phase from the VAF inside a gain (T3, T6)

- **Today:** only the parental origin phases a pair. Without a trio, a pair gets T3.
- **Seen in real data:** a SNV inside a CN = 3 gain, with no trio: T3.
- **Biology:** inside a CN = 3 gain, a SNV on the duplicated allele shows a VAF of about 0.67 (cis), and a SNV on the other allele about 0.33 (trans). The VAF could phase the pairs that have no trio.

> [!IMPORTANT]
> **Question for the geneticist:** phase the pairs without a trio from the VAF inside a gain (≈ 0.67 cis, ≈ 0.33 trans)?
