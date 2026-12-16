# RAD-605: Detect SNV × CNV compound heterozygotes and classify their phase

## Story

- **Link:** [RAD-605](https://ferlab-crsj.atlassian.net/browse/RAD-605)
- **Assigned reviewer:** Celine
- **Status:** Approved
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

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |

## Appendix: biology review

The biology decisions of this plan, one per section, each with a question for the geneticist. The rule ids are those of the Story section. Reference genome: GRCh38.

### 1. Pair on MANE transcripts, CNV on the CDS (P1, P2)

- **Decision:**
  - SNV: a consequence on a MANE Select or MANE Plus Clinical transcript of G.
  - CNV: overlaps a CDS segment of one of these transcripts. A partial overlap is enough.
  - A CNV on the UTRs, the promoter or an intron only: no pair. A gene with no MANE transcript: no pair.
  - One pair per gene.
- **Why the CDS, not the exons:** in a gene with one coding exon, the Ensembl exon phases cannot tell the coding exon from a UTR-only exon ([Ensembl Exon.pm](https://ensembl-hive.readthedocs.io/en/main/perl/Exon_8pm_source.html)).

> [!IMPORTANT]
> **Question for the geneticist:** we pair a CNV only when it overlaps the MANE CDS of G. Should a CNV that removes only the promoter, the UTRs or an intron of G also pair? Is MANE Select plus MANE Plus Clinical the right set of transcripts?

### 2. Copy numbers that can pair (C1, C2)

- **Decision:**

  | Copy number | Position against G | Eligible |
  |---|---|---|
  | CN = 0 | any | no |
  | CN = 1 | overlaps a MANE CDS | yes |
  | CN ≥ 3 | one or two breakpoints in G | yes |
  | CN ≥ 3 | contains all of G | no |
  | no CN value | any | no |

  Breakpoints: the called coordinates of the CNV.
- **No CN value:** a safeguard only. On 2026-12-15, no germline CNV occurrence with a NULL `cn` was found in any environment, and the CNV post-processing pipeline keeps only the proband's own calls, which have a CN.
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
- **Known limit (separate ticket):** the cohort count includes the proband's parents. In a small tenant, one carrier parent alone can reach 5 % and remove a true pair.

> [!IMPORTANT]
> **Question for the geneticist:** is 5 % the right cut-off, for both SNV and CNV? We treat a missing gnomAD frequency as 0, so the variant passes: is that right? How urgent is it to remove the proband's parents from the cohort count?

### 5. CNV frequency: two CNVs match by position and size, not by gene (C3, C4)

- **Decision (unchanged from today):**
  - Match: same chromosome, same class (gains together, losses together), overlap ≥ 80 % of each length.
  - Same rule for the cohort and for gnomAD-SV. Several gnomAD-SV matches: the highest frequency is kept.
  - Cohort count: patients with a PASS CNV that matches, over the patients with any CNV call.
  - Ignored: the genes and exons hit, and the copy number (CN = 0 and CN = 1 are both losses).
- **Why not exact breakpoints:** two samples rarely give the same breakpoints.
- **Consequences of the rule:**
  - A small deletion inside a large one does not match, even when both remove exons of G: the small one covers less than 80 % of the large one.
  - Two similar deletions match, even when only one of them removes a coding exon.
- **Options for "the same CNV":**

  | Option | Two CNVs are the same when | Status |
  |---|---|---|
  | A. Reciprocal overlap 80 % | Same class, overlap ≥ 80 % of each length | Used today. Kept in this story. |
  | B. Same gene | Same class, both overlap the MANE CDS of G | Not planned |
  | C. Same MANE CDS exons | Same class, same CDS exons of G hit | Separate ticket |

> [!IMPORTANT]
> **Question for the geneticist:** for the cohort frequency of a CNV, must "the same CNV" mean option A, B or C? Must CN = 0 and CN = 1 count as the same event? Is 80 % reciprocal overlap a good threshold for gnomAD-SV?

### 6. The SNV needs a retained VEP term or a SpliceAI score (S1)

- **Decision:**
  - The consequence on the MANE transcript has a retained [VEP](https://mart.ensembl.org/info/genome/variation/prediction/predicted_data.html) term, or a SpliceAI delta score > 0.2.
  - Retained: every HIGH and MODERATE term, plus four LOW splice terms: `splice_region_variant`, `splice_donor_5th_base_variant`, `splice_donor_region_variant`, `splice_polypyrimidine_tract_variant`.
  - A synonymous variant passes only with SpliceAI.

> [!IMPORTANT]
> **Question for the geneticist:** please validate the list of retained terms. Is SpliceAI > 0.2 the right threshold?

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

> [!IMPORTANT]
> **Question for the geneticist:** is DRAGEN's PASS enough for the CNV, or do you want a minimum quality or size for a pair?

### 9. CNV source: slivar when it exists, DRAGEN otherwise

- **Decision:**
  - Use the slivar CNV set when the sequencing has one, else the DRAGEN set.
  - Only slivar gives the parental origin of a CNV. With a DRAGEN-only CNV set, the pair has no trio phase: T3, HC_CANDIDATE.
- **When it happens:** only when the CNV post-processing pipeline excludes or has not yet run the case (for example a member with a non-DRAGEN alignment, or mixed experimental strategies). The result is never a false HC, so no geneticist question.

### 10. Status: the first matching row wins (T1 to T6)

- **Decision:**

  | # | Condition | Status |
  |---|---|---|
  | T1 | Deletion CN = 1, SNV inside, VAF ≥ 0.9, HOM, depth ≥ 15, away from the breakpoints | HC |
  | T2 | Deletion CN = 1, SNV inside, any other case | HC_CANDIDATE: VAF in IGV |
  | T3 | No trio phase for both variants | HC_CANDIDATE: no trio |
  | T4 | Trio: the SNV or the CNV is de novo | HC_CANDIDATE: phase in IGV |
  | T5a | Trio, in trans, gain with one breakpoint in G | HC_CANDIDATE: disruption in IGV |
  | T5 | Trio, inherited from different parents (in trans) | HC |
  | T6 | Trio, inherited from the same parent (in cis) | not stored |

  A doubtful case never gets HC. HC comes only from T1 and T5.

> [!IMPORTANT]
> **Question for the geneticist:** is this order of the rows right?

### 11. HC without a trio: a HOM SNV inside a deletion (T1, T2)

- **Decision:**
  - HC only if: VAF ≥ 0.9, zygosity HOM, depth ≥ 15 reads, and the SNV outside the confidence intervals of the breakpoints.
  - Otherwise T2, also when the VAF is missing or the zygosity is unknown.
- **Why:** low depth, no VAF or a SNV near a breakpoint is a doubtful case.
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
  - Cis pairs: not stored.
- **Assumption:** T5 trusts the declared pedigree. A sample swap or false paternity gives a false HC. No kinship check in this story.

> [!IMPORTANT]
> **Question for the geneticist:** T5 trusts the declared pedigree. Is HC in trans acceptable on that basis? We drop the cis pairs. Should we keep them with a "cis" status instead?

### 13. Open: where does G begin and end? (C1, C2, T5a)

- **Option A, the whole gene:** UTRs and introns included. A breakpoint in an intron is inside G.
- **Option B, the MANE CDS:** the same edges as P2.

> [!IMPORTANT]
> **Question for the geneticist:** which edges for the breakpoint rules: the whole gene or the MANE CDS? (Open question "Edges of G" above.)
