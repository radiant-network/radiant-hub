# RAD-530: Load the per-sample QC metrics.json into StarRocks tables

## Story

- **Link:** [RAD-530](https://ferlab-crsj.atlassian.net/browse/RAD-530) (part of [RAD-152](https://ferlab-crsj.atlassian.net/browse/RAD-152), Quality Control tab)
- **Assigned reviewer:** Jeremy Costanza
- **Status:** Draft
- **Branch (all repos):** `feat/rad-530-qc-metrics`
- **Acceptance criteria** (copied from the story on 2026-12-08):
  - **AC1 (germline metrics):** each member of a germline case has its alignment, variant and CNV metrics, sex check and pedigree verdict, linked to the case, the sequencing experiment and the QC task.
  - **AC2 (relatedness):** each pair of members of a trio has one row with the expected relationship, the measured relatedness and the pipeline's verdict.
  - **AC3 (raw metrics):** the raw DRAGEN or Picard metrics of a sample are kept with their source labels.
  - **AC4 (nulls):** a `null` metric is stored as null, never as 0.
  - **AC5 (tumor-only):** the tumor has its metrics, `na` sex and pedigree verdicts, and no relatedness row.
  - **AC6 (timing):** a registered QC task's metrics are loaded once the daily case scheduler run has finished.
  - **AC7 (idempotence and re-runs):** a second load duplicates no row; a case QC'd twice keeps both runs, each under its own QC task.
  - **AC8 (backfill):** QC tasks registered before deployment are loaded.
  - **AC9 (bad file):** a file whose `schema_version` is not 1.x (or has none), or that cannot be read, is skipped; the other files load, and the run fails and names it.

## Chosen approach

**Summary:** a new DAG, started by the case scheduler after the QC DAG, finds every `quality_control_metrics` task whose `metrics.json` documents are not loaded yet, parses each file in Python, and writes three new per-tenant tables: `qc_metric_raw` (every value as the file names it), `qc_metric` (canonical keys, the only metrics table the API story will read) and `qc_relatedness`. The tables and the normalisation follow the POC (`poc/gene-coverage`, `poc/qc_metrics/`), adapted to the v2.1.0 `metrics.json` and to today's ETL.

### etl

- **DAG:** `radiant-import-qc-metrics`, triggered by the case scheduler after the QC cases DAG, whatever the QC outcome, as the scheduler triggers the others. It can also run by hand. Run config: `excluded_tenants` (list of strings, optional, default `$RADIANT_ETL_EXCLUDED_TENANTS`, as the other cases DAGs; example `["tenant2"]`).
- **Discovery:** the QC tasks that have `aggqc` / `json` output documents and no row in `qc_metric_raw`, per tenant. The first run loads every task registered since RAD-153 (the backfill, AC8), and each later run loads the new ones (AC6).
- **Parsing:** a Python task reads each file from S3 (a few KB), checks `schema_version` 1.x, and flattens it. A bad file (other version, no version, unreadable) is skipped; the other files load, then the task fails and names each bad file (AC9), as the gene coverage load does.
- **Table `qc_metric_raw`** (per tenant): one row per (QC task, sequencing experiment, section, metric), with `case_id`, a number or a text value, and the section as the file names it (`qc_metrics.aln_metrics`, `pedigree`, one per DRAGEN file type, one per Picard tool; see the schema below). It holds every value of the file, with its source label (AC3) and its nulls (AC4), for audit and to re-normalise without reading S3 again.
- **Table `qc_metric`** (per tenant): one row per (QC task, sequencing experiment, canonical key) with a value, with `case_id`, a number or a text value, `source` (`dragen`, `picard` or `qc_pipeline`) and the technical key `strategy` (`wgs` / `wxs`). A key with no value has no row: the API reads it as null, never 0 (AC4). The keys are the POC's (alignment, coverage, WES enrichment, sex, variants and callability, CNV; AC1), from DRAGEN and Picard, plus the pipeline's `sex_check` and `pedigree_validation` verdicts. The GA4GH `aln_metrics` and `variant_metrics` stay in the raw table only, as in the POC: they are not the quantities the tab shows.
- **Normalisation:** the POC's rules, ported into the ETL package with their tests: coverage from the genome for WGS, from the QC coverage region then the capture then the target bed for WES (strategy from the experiment's `experimental_strategy_code`); Picard first, DRAGEN as fallback; derived values (unique reads, % on target, % off bait, passing CNVs); percentages on 0–100; "NA" as no value. Adapted to v2.1.0: each `dragen_metrics` file type maps to the POC's module; the duplicate reads percentage is derived (v2.1.0 drops DRAGEN's percentage column); CNV counts come from `cnv_metrics`; AT and GC dropout come from Picard only (v2.1.0 has no DRAGEN GC metrics).
- **Table `qc_relatedness`** (per tenant): one row per (QC task, sample pair), with both experiments, the expected relationship and relatedness, the measured relatedness, `ibs0`, `ibs2` and the pipeline's `verdict` (AC2). The file lists each pair in both samples' JSON: the load keeps one row per pair. A pair whose partner matches no member of the QC task is skipped and counted in the run log (somalier runs per family, so this is not expected).
- **Names and keys:** no `germline__` prefix, since tumor-only cases load too (as `gene_coverage`). Every primary key starts with the QC task, so a QC re-run (a new task) adds its own rows and a second load of the same task changes nothing (AC7). The reader takes the newest QC task of the case. The POC keyed on the sample or the case, which a re-run would overwrite.
- **Source:** quality-control-pipeline v2.1.0 (the pinned revision) writes `schema_version` `"1.0"`, `biosample.id` (the aliquot), `qc_metrics` (`aln_metrics`, `variant_metrics`, `cnv_metrics`: flat, typed, every key always present, `null` when missing), `pedigree` (`sex_check`, `pedigree_validation`, `inferred_sex`, `relatedness` list) and the raw `dragen_metrics` / `picard_metrics` (free-form labels, by platform) ([output doc](https://github.com/Ferlab-Ste-Justine/quality-control-pipeline/blob/v2.1.0/docs/output.md)). No JSON Schema exists for the file.
- **Sample:** `biosample.id` is matched to the QC task's context (`case_id`, `sequencing_experiment_id`) through the experiment's aliquot. Relatedness `sample_b` is matched the same way.
- **Statuses:** the load stores the raw values and the verdicts already in the file (`sex_check`, `pedigree_validation`, one `verdict` per relatedness pair). It computes no status: the API sets the pass/warning/fail status of each metric and returns the limits, as RAD-532 does for gene coverage. The pipeline's own alignment, coverage and contamination checks are in its HTML only, not in the JSON.
- **Access path:** the ETL's own StarRocks connection writes; the clinical tables are read through the existing JDBC catalog, as for the gene coverage load.
- **Migration:** a new migration file creates the tables in each tenant database, with an upgrade note, as RAD-315 did. No change to an existing table.

#### Schema

Three StarRocks primary key tables per tenant, distributed by `task_id`. A second load of the same task upserts the same keys (AC7).

`qc_metric_raw`, key (`task_id`, `seq_id`, `section`, `metric`):

| Column | Type | Content |
|---|---|---|
| `task_id` | INT | the `quality_control_metrics` task |
| `seq_id` | INT | the sequencing experiment, from `biosample.id` |
| `section` | VARCHAR(128) | the JSON path of the object that holds the metric: `qc_metrics.aln_metrics`, `pedigree`, `dragen_metrics.mapping_metrics`, `picard_metrics.HsMetrics`… |
| `metric` | VARCHAR(512) | the key as the file names it |
| `case_id` | INT | the case of the QC task |
| `value_number` | DOUBLE | a numeric value, else null |
| `value_text` | VARCHAR(1024) | a text value, else null; both null for a JSON `null` (AC4) |

`qc_metric`, key (`task_id`, `seq_id`, `key`):

| Column | Type | Content |
|---|---|---|
| `task_id`, `seq_id`, `case_id` | INT | as in `qc_metric_raw` |
| `key` | VARCHAR(64) | the canonical key (`mean_coverage`, `contamination`, `sex_check`…), or `strategy` |
| `value_number` | DOUBLE | in display units: percentages on 0–100 |
| `value_text` | VARCHAR(1024) | a text value (`strategy`, `ploidy_estimation`, the verdicts) |
| `source` | VARCHAR(16) | `dragen`, `picard` or `qc_pipeline`; null on `strategy` |

`qc_relatedness`, key (`task_id`, `seq_id_a`, `seq_id_b`), with `seq_id_a` < `seq_id_b` so each pair has one row:

| Column | Type | Content |
|---|---|---|
| `task_id`, `case_id` | INT | as in `qc_metric_raw` |
| `seq_id_a`, `seq_id_b` | INT | the two sequencing experiments of the pair |
| `expected_relationship` | VARCHAR(32) | from the pedigree: `Parent-child`, `Sib-sib`, `Unrelated`, `Other` |
| `expected_relatedness`, `relatedness` | DOUBLE | expected and measured by somalier |
| `ibs0`, `ibs2` | BIGINT | somalier's IBS counts |
| `verdict` | VARCHAR(16) | `pass`, `warn` or `fail`, from the pipeline |

#### Example

Synthetic WGS trio: case 1, QC task 501, proband `seq_id` 11, mother 12, father 13. Part of the proband's `metrics.json`:

```json
{
  "schema_version": "1.0",
  "biosample": {"id": "ALQ-11"},
  "qc_metrics": {"aln_metrics": {"pct_reads_mapped": 99.2, "cross_contamination_rate": null}},
  "pedigree": {"sex_check": "pass", "pedigree_validation": "pass",
               "relatedness": [{"sample_b": "ALQ-12", "expected_relationship": "Parent-child",
                                "expected_relatedness": 0.5, "relatedness": 0.49, "ibs0": 12, "ibs2": 5310, "verdict": "pass"}]},
  "dragen_metrics": {"mapping_metrics": {"Total input reads": 812345678, "Estimated sample contamination": 0.0012},
                     "wgs_coverage_metrics": {"Average alignment coverage over genome": 41.3}}
}
```

`qc_metric_raw` (extract):

| task_id | seq_id | section | metric | case_id | value_number | value_text |
|---|---|---|---|---|---|---|
| 501 | 11 | `qc_metrics.aln_metrics` | `pct_reads_mapped` | 1 | 99.2 | |
| 501 | 11 | `qc_metrics.aln_metrics` | `cross_contamination_rate` | 1 | | |
| 501 | 11 | `pedigree` | `sex_check` | 1 | | pass |
| 501 | 11 | `dragen_metrics.mapping_metrics` | `Estimated sample contamination` | 1 | 0.0012 | |
| 501 | 11 | `dragen_metrics.wgs_coverage_metrics` | `Average alignment coverage over genome` | 1 | 41.3 | |

`qc_metric` (extract): the contamination fraction becomes a percentage; the null `cross_contamination_rate` gives no row.

| task_id | seq_id | key | case_id | value_number | value_text | source |
|---|---|---|---|---|---|---|
| 501 | 11 | `strategy` | 1 | | wgs | |
| 501 | 11 | `total_input_reads` | 1 | 812345678 | | dragen |
| 501 | 11 | `contamination` | 1 | 0.12 | | dragen |
| 501 | 11 | `mean_coverage` | 1 | 41.3 | | dragen |
| 501 | 11 | `sex_check` | 1 | | pass | qc_pipeline |
| 501 | 11 | `pedigree_validation` | 1 | | pass | qc_pipeline |

`qc_relatedness`: the pair is listed in both the proband's and the mother's file, and loads once.

| task_id | seq_id_a | seq_id_b | case_id | expected_relationship | expected_relatedness | relatedness | ibs0 | ibs2 | verdict |
|---|---|---|---|---|---|---|---|---|---|
| 501 | 11 | 12 | 1 | Parent-child | 0.5 | 0.49 | 12 | 5310 | pass |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new QC metrics DAG and its doc, case scheduler, per-tenant table mapping, init DDL and migration, upgrade note, clinical seeds and synthetic `metrics.json` fixtures, tests | new / modified |

The portal and the MCP need no change. The portal reads no QC metric today; it only hides the `metrics.json` from the files list (RAD-153). The MCP CI checks only the tables its catalog already lists, so new tables cannot break it.

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Load the per-sample QC metrics | etl | DDL and migration, new DAG (discovery, parsing and version check, insert), case scheduler trigger, DAG doc, upgrade note, seeds and fixtures, unit and integration tests | — | yes (new tables, no reader) |

No Labels or UX task: nothing is shown to users.

## Merge and rollout order

1. etl: run the migration in each tenant database, then deploy. Without the tables, the new DAG fails at each scheduler run.
2. etl: the first scheduler run (or a manual run) loads every QC task registered since RAD-153 (AC8). Check the row counts per case on QA.

No feature flag. The backfill of QC tasks since RAD-153 needs no script: the discovery picks them up. Old QLIN cases (`QC_report.json`): frozen scope.

## Test strategy

### etl

- **AC1, AC2, AC3, AC5:** integration test on seeded QC tasks (a DRAGEN trio, a Picard sample and a tumor-only case), each with synthetic `metrics.json` files on the local S3: raw and canonical rows per member, relatedness rows per pair, none for the tumor.
- **AC1, AC3:** unit tests of the normalisation, ported from the POC and moved to v2.1.0 inputs: WGS and WES strategies, Picard over DRAGEN, derived values, units, both coverage bracket spellings.
- **AC4:** a fixture with `null` metrics: null in `qc_metric_raw`, no row in `qc_metric`, never 0.
- **AC6:** the case scheduler test checks the new DAG is triggered after the QC cases DAG, whatever its outcome.
- **AC7:** the same task loaded twice gives the same row count; a second QC task of the same case adds its rows.
- **AC8:** the discovery test: a task with files and no rows is picked up.
- **AC9:** unit tests of the parsing on a v2.0.0-shaped file, a `schema_version` 2.0 file and a broken file; integration test that the good files of the run still load and the run fails naming the bad one.

### QA (manual)

- **AC1, AC2, AC8:** after the first load in QA, compare one real trio's loaded values with the MultiQC report of the same task.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data: relatedness and sex check can reveal a non-paternity or a sex mismatch | The rows go to the tenant database only, under the same access as the case. The MCP reaches them only through Ranger, under the caller's JWT. A relatedness pair is kept only when both samples are members of the QC task. |
| Genomic formats or data: no formal schema, nulls, platform-dependent sections | The load checks `schema_version` 1.x per file and fails on any other (AC9). Every value keeps its source label in `qc_metric_raw` (AC3); nulls never become 0 (AC4). The normalisation reads the platform-dependent sections by strategy, with the POC's tests. Fixtures cover DRAGEN and Picard. |

## Frozen scope

### all

- API and UI (separate stories). Gene coverage (RAD-315).
- Old QLIN cases and their `QC_report.json`.
- The pass/warning/fail status of each metric and its thresholds: the API story.

### etl

- No change to the QC pipeline, its pin, or how the QC outputs are registered.
- Files from pipeline v2.0.0 (no `schema_version`): not loaded.
- The POC's MultiQC archive and QLIN `QC_report.json` parsers: not ported (the archive is not read; old QLIN cases are out of scope).

## Open questions

### etl

- **Portal side of the POC:** the epic says `poc/gene-coverage` also exists in the portal (sequencing quality handler, QC tab); only the ETL side is pushed (2026-12-08). Proposal: ask Jeremy Costanza to push it, to check the canonical keys against what the API story will read.

## Approval

| | |
|---|---|
| Reviewer | Jeremy Costanza |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
