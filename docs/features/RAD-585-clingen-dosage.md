# RAD-585: Load the ClinGen dosage sensitivity gene and region lists

## Story

- **Link:** [RAD-585](https://ferlab-crsj.atlassian.net/browse/RAD-585) (epic [RAD-366](https://ferlab-crsj.atlassian.net/browse/RAD-366); blocked by [RAD-584](https://ferlab-crsj.atlassian.net/browse/RAD-584), HGNC reference)
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch (all repos):** `feat/rad-585-clingen-dosage`

Acceptance criteria of the story, cited below as AC 1 to AC 6:

1. The gene table holds one row per curated gene: symbol, NCBI Gene ID, `hgnc_id`, chromosome without `chr`, start, end, HI and TS scores.
2. The region table holds one row per located region: ISCA ID, name, chromosome without `chr`, start, end, HI and TS scores. Regions with a `tbd` location are skipped and counted in the task log.
3. A score marked "Not yet evaluated" is stored apart from 0 (null), and 0 stays 0.
4. A gene whose NCBI Gene ID matches the HGNC reference gets its `hgnc_id`; otherwise `hgnc_id` is null and the row is still loaded.
5. The MECP2 gene has TS 0 while the region that contains it has TS 3, and the 22q11.2 DiGeorge region has HI 3.
6. A second import on the same files gives the same row counts, and the release is recorded in `open_data_release`.

## Chosen approach

**Summary:** OpenDataLake downloads the two ClinGen lists every day and publishes them as Iceberg contracts, like HGNC (RAD-584). The ETL copies them into two StarRocks tables in `import_open_data` and adds the `hgnc_id` from `hgnc_gene_lookup`. This path gives the automatic refresh, the raw history and the `open_data_release` record (AC 6) that every open-data source already has.

### opendatalake

- **Source:** a new source `clingen_dosage`, `UpdateMode.AUTO`, with two download configs: the [gene list](https://ftp.clinicalgenome.org/ClinGen_gene_curation_list_GRCh38.tsv) and the [region list](https://ftp.clinicalgenome.org/ClinGen_region_curation_list_GRCh38.tsv), GRCh38. The name leaves `clingen` free for the gene-disease validity of RAD-547.
- **Version:** the date on the second header line of the gene list (`#15 Dec,2026` → `2026-12-15`). It is read with a byte range, as Orphanet reads its `<JDBOR version>`. ClinGen regenerates both files every day, so a new version lands daily, even when nothing changed: each one stores about 350 KB of raw files, runs one EMR job and adds one Iceberg branch per table, with no cleanup today. Accepted: the cost is small and Radiant reads weekly. ClinGen keeps no archive: the raw copy in the ODL is the only way to replay a version.
- **Contracts:** one Spark command writes two tables, as `hgnc` writes `hgnc_v1` and `hgnc_withdrawn_v1`. Schemas below.
- **Reading:** each list is read as one binary file and parsed on the driver (about 250 KB and 100 KB), as `HpoTerms_v1` and `Orphanet_v1` do. The CSV reader cannot keep the header: five `#` lines precede it and it starts with `#` too.
- **Parsing:** the `chr` prefix is removed (`chr22` → `22`). Positions stay as ClinGen gives them (1-based, inclusive). Scores become integers: `Not yet evaluated` and an empty cell → null, `0` stays `0`, `30`, `40` and `-1` are kept. Rows with a `tbd` location (regions only today) are dropped and their count is logged. The job fails on a header that is not the expected 23 columns, a malformed location or an unknown score value.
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
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` per table from its contract, as for `gnomad_constraint`. The gene insert left-joins `hgnc_gene_lookup` on `id_type = 'entrez'` and `id = CAST(ncbi_gene_id AS STRING)` (`id` is a VARCHAR). Without a match, `hgnc_id` is null and the row is kept.
- **Order and gate:** both inserts run after `insert_hgnc_gene_lookup` and are skipped when their ClinGen contract is held back, as `clinvar_rcv` is: there is no pre-contract table to read. The gene insert is rebuilt when `clingen_dosage_gene_v1` or one of the HGNC sources moves, the region insert when `clingen_dosage_region_v1` moves.
- **Score `-1`:** kept as ClinGen publishes it. The column comments of both tables say it is not a dosage score, so a reader treats it as not evaluated.
- **Release:** both contracts enter `ICEBERG_OPEN_DATA_CONTRACT_MAPPING`, so `open_data_release` records them like every contract source. They are not added to the reannotation watch lists: nothing is denormalised, and the portal will compute the CNV score at read time.
- **Weekly refresh:** every Saturday, `reannotate_open_data` triggers `import_open_data`, which reads the latest ClinGen version.
- **QA (dbt):** sources for both tables. Tests on the score dictionary (`-1`, 0, 1, 2, 3, 30, 40, null), on the `hgnc_id` format, and on the two reference cases of the story: the MECP2 gene has TS 0 inside the TS 3 region `ISCA-46304` ("Xq28 region (includes MECP2)"), and the 22q11.2 DiGeorge region `ISCA-37446` ("22q11.2 recurrent (DGS) region", includes TBX1) has HI 3. No region name contains "DiGeorge", and three 22q11.2 regions have HI 3: the test names the ID.

`clingen_dosage_gene`: primary key `ncbi_gene_id`, 1 bucket (~1.5 k rows).

| Column | Type | Content |
|---|---|---|
| `ncbi_gene_id` | INT NOT NULL | NCBI Gene ID |
| `symbol` | VARCHAR(64) NOT NULL | symbol as ClinGen writes it |
| `hgnc_id` | VARCHAR(32) NULL | from `hgnc_gene_lookup`; null when the NCBI id does not resolve |
| `cytoband` | VARCHAR(32) NULL | |
| `chromosome` | VARCHAR(10) NOT NULL | without `chr`, as in `ensembl_gene` |
| `start`, `end` | BIGINT NOT NULL | 1-based, inclusive |
| `hi_score`, `ts_score` | TINYINT NULL | null = not evaluated; `-1` is not a dosage score, read it as not evaluated |
| `date_last_evaluated` | DATE NULL | |

`clingen_dosage_region`: primary key `isca_id`, 1 bucket (~500 rows).

| Column | Type | Content |
|---|---|---|
| `isca_id` | VARCHAR(32) NOT NULL | e.g. `ISCA-37446` |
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
2. etl: task 2, after RAD-584 is deployed. Run the init DAG (creates the two tables), then `import_open_data` without `force_import`: the two sources have no `open_data_release` row yet, so the gate loads them. Run the init DAG before the next Saturday: the preflight of `reannotate_open_data` fails when any open-data table is missing, so one missing ClinGen table stops the whole weekly refresh, for every source. Where the ODL contracts are not published yet, hold both ClinGen sources back first. Steps in `upgrade-notes/RAD-585.yaml`.
3. Same order on prod.

No backfill: the tables are rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit tests on the IGV fixtures of the ETL repo, plus MECP2, VCAN (TS `-1`), BPHL (HI 40) and `ISCA-46287` (empty HI): one row per located gene and region, `chr` removed, `tbd` regions dropped and counted, `Not yet evaluated` and empty → null, `0` → `0`, `-1` kept (AC 1, 2, 3).<br>• The job fails on a changed header, a malformed location, an unknown score.<br>• Version parsing test on the header date. |
| etl | • Integration test of the two inserts on the local stack: the HGNC join sets `hgnc_id` on a known gene and leaves it null on an unknown NCBI id (AC 4).<br>• Running the import twice gives the same row counts, and `open_data_release` has both sources (AC 6). |
| QA (manual) | • dbt reference tests on QA data: MECP2 gene TS 0 inside `ISCA-46304` TS 3, 22q11.2 DiGeorge region `ISCA-37446` HI 3 (AC 5).<br>• Count of genes without `hgnc_id`, expected near 0. |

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
| opendatalake | • **Score `-1`** (VCAN, TS): settled in review. Kept in the contract and the tables, documented in the column comments as not a score.<br>• **Daily versions:** settled in review. Accepted, cost written under Version. Alternative left aside: version on a hash of the content, more code. |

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
