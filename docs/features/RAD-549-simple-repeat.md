# RAD-549: Load the UCSC simpleRepeat tandem repeats into StarRocks

## Story

- **Link:** [RAD-549](https://ferlab-crsj.atlassian.net/browse/RAD-549) (epic [RAD-70](https://ferlab-crsj.atlassian.net/browse/RAD-70), ACMG classification)
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch (all repos):** `feat/rad-549-simple-repeat`

## Chosen approach

**Summary:** OpenDataLake publishes the UCSC simpleRepeat file as an Iceberg contract, one row per repeat. The ETL copies it in `import_open_data` into a StarRocks table with one row per 10 kb bin, so that the ACMG classifier finds the repeats of a position with an equi-join. This is the path of every open-data source, as for ClinGen dosage (RAD-585).

### opendatalake

- **Source:** a new source `ucsc_simple_repeat`, `UpdateMode.AUTO`, one download config: [simpleRepeat.txt.gz](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/simpleRepeat.txt.gz), hg38.
- **Version:** the `Last-Modified` date of the file, read with a HEAD request (`2022-10-19` today). UCSC keeps no dated copy of a database dump: the raw copy in the ODL is the only way to replay a version.
- **Contract:** `ucsc_simple_repeat_v1`, one row per line of the file, alt, fix, random and Un contigs included. Schema below.
- **Parsing:** the dump has no header ([table schema](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/simpleRepeat.sql), 17 columns). A row with another column count, or a non-numeric coordinate, fails the job. The `chr` prefix is removed. `start` = `chromStart + 1`, `end` = `chromEnd` (UCSC is 0-based, half-open; [UCSC FAQ](https://genome.ucsc.edu/FAQ/FAQtracks.html#tracks1)).
- **Docs:** release notes for the contract, one entry in `contracts.yml`.

`ucsc_simple_repeat_v1`: 1,049,715 rows on 2022-10-19.

| Column | Type | From the dump |
|---|---|---|
| `chromosome` | string | `chrom`, without `chr` |
| `start` | long | `chromStart` + 1 |
| `end` | long | `chromEnd` |
| `period` | int | `period` |
| `copy_number` | double | `copyNum` |

### etl

- **Table:** a new shared open-data table `ucsc_simple_repeat`, created by the init DAG (`IF NOT EXISTS`). Duplicate key `(chromosome, bin)`, distributed on the same columns.
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` from the contract, with the usual gate. It keeps chr1-22, X, Y and M, the list the spliceAI insert already uses, and writes one row per bin the repeat touches (`bin` = position DIV 10,000), as the germline CNV occurrence inserts already bin their intervals. 997,384 rows for `2022-10-19`.
- **Release:** the contract enters the open-data contract mapping, so `open_data_release` records its version. It is not added to the reannotation watch lists: nothing is denormalised.
- **Reader:** the ACMG classifier (RAD-70) joins a variant on `chromosome` and `bin = start DIV 10,000`, then checks the interval. A repeat listed twice with two periods gives two rows: the reader asks "inside a repeat or not", so duplicates do not change its answer.
- **QA (dbt):** a source for the table; tests on `start <= end`, on `bin` between `start DIV 10,000` and `end DIV 10,000`, and on the chromosome list.

`ucsc_simple_repeat`:

| Column | Type | Content |
|---|---|---|
| `chromosome` | VARCHAR(10) NOT NULL | without `chr`, as in the variant tables |
| `bin` | INT NOT NULL | 10 kb bin of the repeat |
| `start`, `end` | BIGINT NOT NULL | 1-based, inclusive |
| `period` | INT NOT NULL | repeat unit length |
| `copy_number` | DOUBLE NOT NULL | number of copies of the unit |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | source config and version discovery, Spark normalizer, contract and release notes, test fixtures | new |
| etl | open-data DDL and insert, `import_open_data` task list and gate, contract mapping, init DAG, dbt sources and tests, `import_open_data` docs | new / modified |

No portal or MCP change. The only reader is the ACMG classifier of RAD-70. The IGV track keeps its own download.

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the simpleRepeat contract | opendatalake | source `ucsc_simple_repeat`, version from `Last-Modified`, normalizer, contract, release notes, unit tests | — | yes (no reader) |
| 2 | Load simpleRepeat into StarRocks | etl | DDL, binned insert, mapping, gate, dbt tests, docs | Task 1 (contract schema) | yes (new table, no reader yet) |

No UX or Labels task: no user-visible text.

## Merge and rollout order

1. opendatalake: task 1 merged and deployed. The daily discovery lands version `2022-10-19`; check the import on QA. Skipped → the ETL import fails on the missing Iceberg table.
2. etl: task 2. Run the init DAG (creates the table), then `import_open_data` with `force_import`. Skipped init → the insert fails on the missing table.
3. Same order on prod.

No backfill: the table is rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit test on a fixture cut from the real dump: one row per line, `chr` removed, first and last base shifted from 0-based to 1-based, an alt contig kept, two repeats with the same interval kept (AC 1, 5).<br>• A row with a missing column fails the job (interoperability risk).<br>• Version test on a `Last-Modified` header (AC 4). |
| etl | • Integration test of the insert on the local stack: a repeat spanning two bins gives two rows, an alt contig gives none, the first and last base of a repeat find it, the bases just outside do not (AC 2, 3, 5).<br>• Running the import twice gives the same row count, and `open_data_release` has the source (AC 4). |
| QA (manual) | • Distinct `(chromosome, start, end, period)` in StarRocks = contract rows on the kept chromosomes, 965,511 for `2022-10-19` (AC 3). |

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Genomic formats: UCSC 0-based, contract and StarRocks 1-based | Shift done once, in the normalizer, tested on the first and last base. The StarRocks insert copies positions as they are, tested on the same edges. |
| Interoperability: headerless dump whose columns could change | Column count and numeric coordinates checked; the ODL job fails and the last good version stays published. |

## Frozen scope

| Module | Not covered |
|---|---|
| all | The functional-repeat rule (polyalanine genes, other ClinVar P/LP indel) and the PM4/BP3 classification: RAD-70. Other UCSC tracks (RepeatMasker, segmental duplications). The IGV track. |
| opendatalake | Other dump columns (score, entropy, consensus sequence, composition). Added in a MINOR when a story reads them. |
| etl | Alt, fix, random and Un contigs: kept in the contract, not loaded. |

## Open questions

| Module | Questions |
|---|---|
| etl | • **Bin size:** 10 kb, as in the POC (99 % of repeats are 1.4 kb or less; the 500 kb ones give ~50 rows). Proposal: keep it. |
| opendatalake | • **Daily HEAD request on a file unchanged since 2022:** proposal: accept it, it lands a version only when the date moves. Alternative: `UpdateMode.MANUAL`, one less class, but a new UCSC file goes unnoticed. |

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
