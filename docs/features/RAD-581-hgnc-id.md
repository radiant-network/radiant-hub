# RAD-581: Derive and store the HGNC ID of genes in the ETL

## Story

- **Link:** [RAD-581](https://ferlab-crsj.atlassian.net/browse/RAD-581) (epic RAD-580)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branch (all repos):** `feat/rad-581-hgnc-id`

## Chosen approach

**Summary:** the ETL keeps the gene id that VEP gives on each consequence, and every table that names a gene gets an `hgnc_id`, read from `hgnc_gene_lookup` (RAD-584) in the StarRocks statements, at load and at each re-annotation.

| Module | Approach |
|---|---|
| etl | • **Gene id of VEP:** the consequence writer already reads the `Gene` field of each CSQ block to find the source. It now stores it as `gene_id` (ENSG on Ensembl blocks, NCBI id on RefSeq blocks, null between genes). New field at the end of the Iceberg consequence table, new column on `snv_consequence`.<br>• **One rule for a consequence:** `gene_id` through the lookup key `ensembl` or `entrez`, else the symbol through the key `symbol`. The lookup already applies the safety rules (an id or symbol of several genes has no row). The alias rows of the lookup are not used: a VEP symbol is not typed by hand, and a short alias can name the wrong gene. Same for the panels.<br>• **Columns added:** `hgnc_id` on `snv_consequence`, `snv_consequence_filter`, `snv_consequence_filter_partitioned`, `snv_staging_variant`, `snv_variant`, `snv_variant_partitioned`, the five gene panels (`omim`, `hpo`, `orphanet`, `ddd`, `cosmic`) and `ensembl_gene`. An `hgnc_id` array, aligned with the existing `symbol` array, on `germline_cnv_occurrence` and `somatic_cnv_occurrence`. An `hgnc_id` array on `clinvar`, from the NCBI ids of `geneinfo`. All nullable, appended at the end of each table.<br>• **Panels by id:** OMIM and HPO use their NCBI gene id, Orphanet and DDD their HGNC id, COSMIC its symbol. The ids are already in the OpenDataLake contracts, so no contract changes. A panel row whose id finds nothing falls back on its symbol.<br>• **CNV:** the genes of a CNV come from the overlap with `ensembl_gene`, so the array reads the new `hgnc_id` of `ensembl_gene`.<br>• **Joins switched to `hgnc_id`:** OMIM inheritance on the variant (insert and re-annotate), SpliceAI on the consequence (insert and re-annotate), and the rule of the consequence filter that drops a RefSeq row when Ensembl has the same gene and consequence. SpliceAI has only a symbol: it gets an `hgnc_id` column, filled by its insert as for the panels (a full reload of the table).<br>• **Re-annotation:** the consequence, variant and CNV re-annotate statements compute `hgnc_id` again from the current lookup. The three HGNC sources open the gates of the `snv_variant`, `snv_consequence` and `cnv_occurrence` branches of `radiant-reannotate-open-data`. All rows then reflect one HGNC release.<br>• **Existing data:** a forced re-annotation fills `hgnc_id` for existing tenants, without a re-import. Their `gene_id` is filled once, by an optional statement of the migration, for the Ensembl rows only (from the Ensembl transcript table of OpenDataLake, exact). RefSeq rows stay null and use the symbol rule until a re-import.<br>• **Readers of the changed tables:** the portal backend (variant, consequence, CNV, panel queries and the tenant gene panel view) and the MCP (free SQL). They ignore the new columns until RAD-582 and RAD-583. |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | SNV consequence writer (Iceberg schema), StarRocks DDL and migrations, SNV consequence / filter / variant statements (insert and re-annotate), CNV occurrence statements (insert and re-annotate), gene panel, `ensembl_gene` and ClinVar inserts, re-annotation gates, data QA, upgrade notes | modified |
| portal (backend) | none in this story (RAD-582). Its hand-made copies of the DDL do not need the new columns yet | - |
| mcp | none in this story (RAD-583) | - |
| opendatalake | none: the contracts already expose the ids | - |
| infra, bioinfo | none | - |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Store the VEP gene id | etl | `gene_id` in the Iceberg consequence table (Python and Rust writers) and on `snv_consequence`, migration with the optional backfill of the Ensembl rows, upgrade note | - | yes (new nullable column, no reader) |
| 2 | HGNC id on the reference tables | etl | `hgnc_id` on the five panels, `ensembl_gene` and ClinVar, filled by their inserts from the id each source has; migration, upgrade note | RAD-584 deployed | yes (no reader) |
| 3 | HGNC id on consequences and variants | etl | `hgnc_id` on the six SNV tables, computed at insert and at re-annotation; the three gene joins switched; HGNC sources in the re-annotation gates; migration, upgrade note | Tasks 1, 2 | yes. Until the forced re-annotation, existing rows have a null `hgnc_id` and lose the OMIM and SpliceAI values that the symbol join gave them: the rollout order covers it |
| 4 | HGNC id on CNV, and data QA | etl | `hgnc_id` array on both CNV occurrence tables (insert and re-annotate), migration; data QA tests on the missing and ambiguous ids | Tasks 2, 3 | yes |

No UX task and no Labels task: the story adds no user-visible text.

## Merge and rollout order

1. etl task 1: add the field to the Iceberg table in place (never with the init DAG, which drops the tables), run the migration on the shared database, then deploy. Skipped: the consequence insert fails on the missing column and every import breaks.
2. etl task 2: run the migration, deploy, then run `radiant-import-open-data` with `force_import` on. Skipped: the panels have no `hgnc_id` and task 3 annotates nothing.
3. etl task 3: run the migration on the shared database and on every tenant database, deploy, then run `radiant-reannotate-open-data` with `force_reannotation` on, with no import running. Skipped: existing variants lose their OMIM inheritance and SpliceAI scores until the next gated run.
4. etl task 4: run the migration on every tenant database, deploy. The forced re-annotation of step 3 can wait for this step, to run it once.

No feature flag. The portal and the MCP keep working at every step: they read `symbol`, which does not change.

## Test strategy

| Module | How the story is proven |
|---|---|
| etl | • **AC 1:** unit tests on the consequence writer, on Ensembl, RefSeq and intergenic blocks.<br>• **AC 2, 3, 8, 9:** StarRocks integration tests on the insert and the re-annotate statements, with fixture genes for each case: found by `gene_id`, found by symbol only, renamed (VEP symbol different from the OMIM symbol, OMIM inheritance filled), ambiguous, absent from HGNC.<br>• **AC 4:** integration test on both CNV statements, array aligned with `symbol`, with a gene that has no HGNC entry.<br>• **AC 5, 6, 7:** integration tests on each panel insert and on ClinVar, one row per kind of id and one row that falls back on the symbol.<br>• **AC 10:** integration test: rows loaded without `hgnc_id`, then the re-annotate statements fill it.<br>• **AC 11:** new data QA tests. |
| QA (manual) | After the forced re-annotation on QA: counts of rows without `hgnc_id` per table and per source, and the OMIM and SpliceAI fill rates before and after. One renamed gene checked by hand on one germline and one somatic case. |

Not tested automatically: the fill rates on real data, which depend on the HGNC release of the day.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Genomic data: an id maps to zero or several HGNC entries, a previous symbol shared by several genes, existing data without `gene_id` | The lookup has no row for an ambiguous id or symbol, so the result is null, never a guess. Fixtures cover each case. Data QA counts the rows without `hgnc_id` and the ambiguous ids. Existing data uses the symbol rule |
| Clinical rules: OMIM, HPO and Orphanet feed the interpretation and ACMG PP4. A wrong mapping attaches a disease to the wrong gene | Panels resolve by the id of their source before the symbol. Before and after fill rates of OMIM inheritance compared on QA: a drop or a jump is investigated before prod |
| Interoperability: OpenDataLake contracts of the panel sources | Checked: OMIM, HPO, Orphanet and DDD expose an id. No contract change |

## Frozen scope

| Module | Not covered |
|---|---|
| etl | • Loading the HGNC reference (RAD-584).<br>• Re-import of existing VCFs to fill `gene_id`.<br>• The primary key of `snv_consequence`: `symbol` stays in it.<br>• Exomiser, gene coverage and compound heterozygote tables: they keep their symbol.<br>• Genes without an HGNC entry keep a null `hgnc_id`. |
| portal, mcp | Reading or joining on `hgnc_id` (RAD-582, RAD-583). The tenant gene panels in PostgreSQL. |
| bioinfo | The VEP options stay as they are: no `HGNC_ID` field in the CSQ. |

## Open questions

| Module | Questions |
|---|---|
| etl | • **Rows with a null `hgnc_id` on both sides of a join.** Today a gene without an HGNC entry still gets its OMIM or SpliceAI value by symbol. A join on `hgnc_id` alone drops it. The story says "never on symbol" and "stay unannotated, as today": the two do not agree for these genes. Decided: count them on QA first, then decide, before task 3.<br>• **HPO gene id format** in the contract table (number alone expected): not verified, check on QA. |
| story / product | • The consequence filter keys its RefSeq rule on `hgnc_id`: a RefSeq row of a gene that Ensembl names differently now counts as the same gene. Confirm that this is wanted. |

## Approval

| | |
|---|---|
| Reviewer | TBD |
| Date | … |
| Plan review duration | … min |
| Decision | … |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
