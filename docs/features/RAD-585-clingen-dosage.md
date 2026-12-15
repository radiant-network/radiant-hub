# RAD-585: Load the ClinGen dosage sensitivity gene and region lists

## Story

- **Link:** [RAD-585](https://ferlab-crsj.atlassian.net/browse/RAD-585) (epic [RAD-366](https://ferlab-crsj.atlassian.net/browse/RAD-366); blocked by [RAD-584](https://ferlab-crsj.atlassian.net/browse/RAD-584), HGNC reference)
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch (all repos):** `feat/rad-585-clingen-dosage`

## Chosen approach

**Summary:** OpenDataLake downloads the two ClinGen lists every day and publishes them as Iceberg contracts, like HGNC (RAD-584). The ETL copies them into two StarRocks tables in `import_open_data` and adds the `hgnc_id` from `hgnc_gene_lookup`. This path gives the automatic refresh, the raw history and the `open_data_release` record (AC 6) that every open-data source already has.

### opendatalake

- **Source:** a new source `clingen_dosage`, `UpdateMode.AUTO`, with two download configs: the [gene list](https://ftp.clinicalgenome.org/ClinGen_gene_curation_list_GRCh38.tsv) and the [region list](https://ftp.clinicalgenome.org/ClinGen_region_curation_list_GRCh38.tsv), GRCh38. The name leaves `clingen` free for the gene-disease validity of RAD-547.
- **Version:** the date on the second header line of the gene list (`#15 Dec,2026` → `2026-12-15`). It is read with a byte range, as Orphanet reads its `<JDBOR version>`. ClinGen regenerates both files every day, so a new version lands daily. ClinGen keeps no archive: the raw copy in the ODL is the only way to replay a version.
- **Contracts:** one Spark command writes two tables, as `hgnc` writes `hgnc_v1` and `hgnc_withdrawn_v1`. Schemas below.
- **Parsing:** the `chr` prefix is removed (`chr22` → `22`). Positions stay as ClinGen gives them (1-based, inclusive). Scores become integers: `Not yet evaluated` and an empty cell → null, `0` stays `0`, `30`, `40` and `-1` are kept. Regions with a `tbd` location are dropped and their count is logged. A header that differs from the expected columns fails the job.
- **Docs:** one release-notes file per contract, one entry each in `contracts.yml`.

`clingen_dosage_gene_v1`: one row per curated gene (1,546 on 2026-12-15, all located).

| Column | Type | From the TSV |
|---|---|---|
| `symbol` | string | Gene Symbol |
| `ncbi_gene_id` | int | Gene ID (unique, always filled) |
| `cytoband` | string | cytoBand |
| `chromosome` | string | Genomic Location, without `chr` |
| `start`, `end` | long | Genomic Location |
| `hi_score`, `ts_score` | int, null when not evaluated | Haploinsufficiency Score, Triplosensitivity Score |
| `date_last_evaluated` | date | Date Last Evaluated |

`clingen_dosage_region_v1`: one row per located region (508 of 516 on 2026-12-15).

| Column | Type | From the TSV |
|---|---|---|
| `isca_id` | string | ISCA ID (unique) |
| `name` | string | ISCA Region Name |
| `cytoband`, `chromosome`, `start`, `end` | as in the gene table | cytoBand, Genomic Location |
| `hi_score`, `ts_score`, `date_last_evaluated` | as in the gene table | same columns |

### etl

- **Tables:** two new shared open-data tables, created by the init DAG (`IF NOT EXISTS`). Schemas below.
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` per table from its contract, as for `gnomad_constraint`. The gene insert left-joins `hgnc_gene_lookup` on `id_type = 'entrez'`. Without a match, `hgnc_id` is null and the row is kept.
- **Order and gate:** the gene insert runs after `insert_hgnc_gene_lookup`. It is rebuilt when `clingen_dosage_gene_v1` or one of the HGNC sources moves. It is skipped when the ClinGen contract is held back, because there is no pre-contract table. The region insert uses the usual gate.
- **Release:** both contracts enter `ICEBERG_OPEN_DATA_CONTRACT_MAPPING`, so `open_data_release` records them like every contract source. They are not added to the reannotation watch lists: nothing is denormalised, and the portal will compute the CNV score at read time.
- **Weekly refresh:** every Saturday, `reannotate_open_data` triggers `import_open_data`, which reads the latest ClinGen version.
- **QA (dbt):** sources for both tables. Tests on the score dictionary (`-1`, 0, 1, 2, 3, 30, 40, null), on the `hgnc_id` format, and on the two reference cases of the story: the MECP2 gene has TS 0 inside a TS 3 region, and the 22q11.2 DiGeorge region (`ISCA-37446`, "22q11.2 recurrent (DGS) region") has HI 3.

`clingen_dosage_gene`: primary key `ncbi_gene_id`, 1 bucket (~1.5 k rows).

| Column | Type | Content |
|---|---|---|
| `ncbi_gene_id` | INT NOT NULL | NCBI Gene ID |
| `symbol` | VARCHAR(64) NOT NULL | symbol as ClinGen writes it |
| `hgnc_id` | VARCHAR(32) NULL | from `hgnc_gene_lookup`; null when the NCBI id does not resolve |
| `cytoband` | VARCHAR(32) NULL | |
| `chromosome` | VARCHAR(10) NOT NULL | without `chr`, as in `ensembl_gene` |
| `start`, `end` | BIGINT NOT NULL | 1-based, inclusive |
| `hi_score`, `ts_score` | TINYINT NULL | null = not evaluated |
| `date_last_evaluated` | DATE NULL | |

`clingen_dosage_region`: primary key `isca_id`, 1 bucket (~500 rows).

| Column | Type | Content |
|---|---|---|
| `isca_id` | VARCHAR(32) NOT NULL | e.g. `ISCA-46294` |
| `name` | VARCHAR(255) NOT NULL | ISCA region name |
| `cytoband`, `chromosome`, `start`, `end` | as in the gene table | |
| `hi_score`, `ts_score`, `date_last_evaluated` | as in the gene table | |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | source config and version discovery, Spark normalizer, contracts and release notes, test fixtures | new |
| etl | open-data DDL and inserts, `import_open_data` task list and gates, contract mapping, init DAG, dbt sources and tests, `import_open_data` / `reannotate_open_data` docs | new / modified |

No portal or MCP change: the new tables have no reader yet. The portal backend story of RAD-366 is the first one.

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the ClinGen dosage contracts | opendatalake | source `clingen_dosage`, version from the header date, normalizer, two contracts, release notes, unit tests on the IGV fixtures | — | yes (no reader) |
| 2 | Load the ClinGen tables into StarRocks | etl | DDL, two inserts with the HGNC join, mapping, gates, dbt tests, docs | Task 1 (contract schema), RAD-584 (`hgnc_gene_lookup`) | yes (new tables, no reader) |

No UX or Labels task: no user-visible text.

## Merge and rollout order

1. opendatalake: task 1 merged and deployed. The daily discovery lands the first version; run the import by hand on QA to check it. Skipped → the ETL import fails on the missing Iceberg tables.
2. etl: task 2, after RAD-584 is deployed. Run the init DAG (creates the two tables), then `import_open_data` without `force_import`: the two sources have no `open_data_release` row yet, so the gate loads them. Skipped init → the inserts fail on the missing tables.
3. Same order on prod.

No backfill: the tables are rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit tests on the gene and region fixtures already in the ETL repo: one row per located gene and region, `chr` removed, `tbd` regions dropped and counted, `Not yet evaluated` → null and `0` → `0` (AC 1, 2, 3).<br>• Version parsing test on the header date. |
| etl | • Integration test of the two inserts on the local stack: the HGNC join sets `hgnc_id` on a known gene and leaves it null on an unknown NCBI id (AC 4).<br>• Running the import twice gives the same row counts, and `open_data_release` has both sources (AC 6). |
| QA (manual) | • dbt reference tests on QA data: MECP2 gene TS 0 with its Xq28 region TS 3, 22q11.2 DiGeorge region `ISCA-37446` HI 3 (AC 5).<br>• Count of genes without `hgnc_id`, expected near 0. |

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Genomic formats: GRCh38 coordinates, chr prefix, unlocated regions | GRCh38 files only. `chr` removed in the normalizer, tested. `tbd` regions dropped and counted. |
| Clinical rules: "Not yet evaluated" ≠ 0, scores 30 / 40 kept | Null for "Not yet evaluated", raw integers otherwise. The dbt dictionary test fails on any other value (catches a new ClinGen code). |
| Interoperability: ClinGen TSV that may change, NCBI Gene ID → HGNC mapping | Header check fails the ODL job; the last good version stays published. Mapping through `hgnc_gene_lookup`, the shared rule of RAD-584; a miss leaves `hgnc_id` null without losing the row. |

## Frozen scope

| Module | Not covered |
|---|---|
| all | CNV score computation, filters, facets (portal backend story); UI (frontend story); MCP access; GRCh37 lists; somatic CNVs. |
| all | ClinGen gene-disease validity (RAD-547); HI for SNVs / PVS1 (RAD-70). |
| opendatalake | Descriptions, PMIDs and disease IDs of the lists. Added in a MINOR when a story reads them. |
| etl | Region ↔ gene link (which genes a region contains): computed by the reader from positions. |

## Open questions

| Module | Questions |
|---|---|
| opendatalake | • **Score `-1`** (VCAN, TS): the analysis treats it as not evaluated. Proposal: keep `-1` in the contract (faithful to the source) and let the portal story treat it as not evaluated.<br>• **Daily versions:** the header date changes every day even when nothing changed. Proposal: accept it (250 KB a day, Radiant reads weekly). Alternative: version on a hash of the content, more code. |

## Approval

| | |
|---|---|
| Reviewer | **to be assigned** |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
