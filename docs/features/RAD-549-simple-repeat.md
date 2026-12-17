# RAD-549: Load the UCSC simpleRepeat tandem repeats into StarRocks

## Story

- **Link:** [RAD-549](https://ferlab-crsj.atlassian.net/browse/RAD-549) (epic [RAD-70](https://ferlab-crsj.atlassian.net/browse/RAD-70), ACMG classification)
- **Assigned reviewer:** Karl Ritchie
- **Acceptance criteria** (from the ticket; AC 2 and 3 also keep chrM, see the deviation log):
  1. Given the UCSC simpleRepeat file, when the OpenDataLake imports it, then its contract has one row per repeat: chromosome (without chr), start and end (1-based, inclusive), period and copy number, and as many rows as the file.
  2. Given the contract, when import_open_data runs, then the StarRocks table has one row per 10 kb bin each repeat touches, on chr1-22, X, Y and M only, and a variant finds its repeats with an equi-join on chromosome and bin.
  3. Given the StarRocks table, when it is compared to the contract, then the distinct repeats on chr1-22, X, Y and M are the same intervals, with no edge shifted by one.
  4. Given a new UCSC file (new Last-Modified date), when the daily discovery and the next import_open_data run, then a new contract version is published, the StarRocks table is replaced, not appended, and open_data_release records the version.
  5. Given the tests, when they run, then they check a repeat spanning two bins, a repeat on an alt contig (in the contract, not in StarRocks), two repeats with the same interval, and the first and last base of a repeat.
- **Status:** Draft
- **Branch (all repos):** `feat/rad-549-simple-repeat`

## Chosen approach

**Summary:** OpenDataLake publishes the UCSC simpleRepeat file as an Iceberg contract, one row per repeat. The ETL copies it in `import_open_data` into a StarRocks table with one row per 10 kb bin, so that the ACMG classifier finds the repeats of a position with an equi-join. This is the path of every open-data source, as for ClinGen dosage (RAD-585).

### opendatalake

- **Source:** a new source `ucsc_simple_repeat`, `UpdateMode.AUTO`, one download config: [simpleRepeat.txt.gz](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/simpleRepeat.txt.gz), hg38.
- **Version:** the `Last-Modified` date of the file, read from the response of a one-byte `Range` GET with the existing `http_get`, as ClinGen reads its header (`2022-10-19` today). UCSC keeps no dated copy of a database dump: the raw copy in the ODL is the only way to replay a version.
- **Contract:** `ucsc_simple_repeat_v1`, one row per line of the file, alt, fix, random and Un contigs included. Schema below.
- **Parsing:** the dump has no header ([table schema](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/simpleRepeat.sql), 17 columns). A row with another column count, or a non-numeric coordinate, period or copy number, fails the job. The dump's first column, UCSC's own `bin` index, is dropped: it is unrelated to the ETL `bin` column. The `chr` prefix is removed. `start` = `chromStart + 1`, `end` = `chromEnd` (UCSC is 0-based, half-open; [UCSC FAQ](https://genome.ucsc.edu/FAQ/FAQtracks.html#tracks1)).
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
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` from the contract, with the usual gate. It keeps chr1-22, X, Y and M, the list the spliceAI insert already uses, and writes one row per bin the repeat touches (`bin` = position DIV 10,000), with the `DIV` + `array_generate` pattern of the germline CNV occurrence inserts (1 Mb bins there). 997,384 rows for `2022-10-19`.
- **Gate:** the task is skipped when the source is held back or did not move: `not mapping.get('iceberg_ucsc_simple_repeat_is_contract') or skip_unchanged(...)`, as `clinvar_rcv` and RAD-585. Not `gated()`: with no pre-contract table, a held-back source has no relation to read, and `gated()` skips it only when `skip_legacy_tables` is set.
- **Release:** the contract enters the open-data contract mapping, so `open_data_release` records its version. It is not added to the reannotation watch lists: nothing is denormalised.
- **Weekly refresh:** a new version reaches StarRocks through the Saturday `reannotate_open_data`, which triggers `import_open_data`.
- **Reader:** the ACMG classifier (RAD-70). The variant `start` is the VCF POS, so for an indel it is the anchor base, usually the base just before the repeat, and a deletion can reach a repeat in the next bin. The lookup therefore covers every bin from `start` to `end + 1` and checks the overlap with the anchor base included:

  ```sql
  FROM variants v, unnest(array_generate(v.start DIV 10000, (v.end + 1) DIV 10000)) AS b(bin)
  JOIN ucsc_simple_repeat r
    ON r.chromosome = v.chromosome AND r.bin = b.bin
   AND r.start - 1 <= v.end AND v.start <= r.end
  ```

  Joining on `start DIV 10000` alone misses these indels and gives PM4 instead of BP3. A repeat listed several times (2 to 5 times, sometimes with the same period) gives several rows: the reader asks "inside a repeat or not", so duplicates do not change its answer.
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
| opendatalake | `sources.py` and the source config (version discovery), Spark dataset config (`EtlConfiguration.scala`, regenerated `*.conf`), `ContractRegistry.scala`, `ImportPublicTable` command, Spark normalizer, `contracts.yml`, release notes, README, test fixtures | new / modified |
| etl | open-data DDL and insert, `import_open_data` task list and gate, contract mapping, init DAG, dbt sources and tests, `reannotate_open_data.md` and `CLAUDE.md`, upgrade note | new / modified |

No portal or MCP change. The only reader is the ACMG classifier of RAD-70. The IGV track keeps its own download.

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the simpleRepeat contract | opendatalake | source `ucsc_simple_repeat`, version from `Last-Modified`, normalizer, contract, release notes, unit tests | — | yes (no reader) |
| 2 | Load simpleRepeat into StarRocks | etl | DDL, binned insert, mapping, gate, dbt tests, docs | Task 1 (contract schema) | yes (new table, no reader yet) |

No UX or Labels task: no user-visible text.

## Merge and rollout order

1. opendatalake: task 1 merged and deployed. The daily discovery lands version `2022-10-19`; check the import on QA. Skipped → the ETL import fails on the missing Iceberg table.
2. etl: task 2, with `upgrade-notes/RAD-549.yaml`. Run the init DAG before the next Saturday: once the table is in `STARROCKS_OPEN_DATA_MAPPING`, the preflight of `reannotate_open_data` requires it, and the weekly refresh fails for every source. Then run `import_open_data` once with `skip_legacy_tables`, not `force_import`, which re-imports every source (hours): a new source has no `open_data_release` row, so the gate loads it anyway. An environment with an explicit `RADIANT_OPEN_DATA_USE_LEGACY_TABLES` list adds `ucsc_simple_repeat` to it until the ODL publishes the contract; with the default `*`, the source stays held back and is never loaded.
3. Same order on prod.

No backfill: the table is rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit test on a fixture cut from the real dump: one row per line, `chr` removed, first and last base shifted from 0-based to 1-based, an alt contig kept, two repeats with the same interval and two periods kept, two with the same interval and the same period kept (AC 1, 5).<br>• A row with a missing column fails the job (interoperability risk).<br>• Version test on a `Last-Modified` header (AC 4). |
| etl | • Integration test of the insert on the local stack: a repeat spanning two bins gives two rows, an alt contig gives none, the first and last base of a repeat find it (AC 2, 3, 5). No test on the bases just outside: for an indel, the reader must find a repeat from its anchor base just before it.<br>• Running the import twice gives the same row count, and `open_data_release` has the source (AC 4). |
| QA (manual) | • Anti-join both ways between the contract rows on the kept chromosomes and `SELECT DISTINCT chromosome, start, end, period, copy_number FROM ucsc_simple_repeat`: 0 rows each way (AC 3). A count cannot catch an edge shifted by one. For reference, 965,510 distinct `(chromosome, start, end, period)` for `2022-10-19`, 965,511 rows (`chr7:62,175,783-62,178,458`, period 342, is listed twice). |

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
| opendatalake | • **Daily request on a file unchanged since 2022:** proposal: accept it, it lands a version only when the date moves. Alternative: `UpdateMode.MANUAL`, one less class, but a new UCSC file goes unnoticed. |

## Approval

| | |
|---|---|
| Reviewer | Karl Ritchie |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| 2026-12-17 | Review of the merged spec (radiant-hub#75): the reader lookup on `start DIV 10000` misses indels anchored before a repeat or crossing a bin; the gate must be the contract-only one; the rollout must not use `force_import` and needs an upgrade note; AC 3 is proven by an anti-join, not a count (965,510 distinct, not 965,511); chrM is kept, unlike AC 2 and 3 of the ticket (no chrM row in the file); the version is read with a `Range` GET, no HEAD helper. Fixed above. | — (the indel lookup is written for RAD-70, which implements the reader) | Karl Ritchie, … |
