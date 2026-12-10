# RAD-530: Load the per-sample QC metrics.json into StarRocks tables

## Story

- **Link:** [RAD-530](https://ferlab-crsj.atlassian.net/browse/RAD-530) (part of [RAD-152](https://ferlab-crsj.atlassian.net/browse/RAD-152), Quality Control tab)
- **Assigned reviewer:** Jeremy Costanza
- **Status:** In review (rework after the review of the first implementation, see the deviation log)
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
  - **AC9 (bad file):** a file whose `schema_version` is not 1.x (or has none), or that cannot be read, is skipped: the other files load, and its QC task is journaled `blocked` with the reason, once (updated in the story on 2026-12-10).

## Chosen approach

**Summary:** a new DAG, started by the case scheduler after quality control and the import, works like the other pipeline DAGs: it reads its facts in SQL, decides each (case, QC task) item in Python, journals the decisions in `pipeline_journal` (`decision_head`), loads the items decided `run`, and journals their outcome. Each `metrics.json` is parsed in Python into three tables: `raw_qc_metric` (every value as the file names it, shared by the tenants like `raw_exomiser`), `qc_metric` (canonical keys, the table the API story will read) and `qc_relatedness`. The normalisation follows the POC (`poc/gene-coverage`, `poc/qc_metrics/`), adapted to the v2.1.0 file.

### etl

- **DAG:** `radiant-import-qc-metrics`, triggered by the case scheduler after the QC cases DAG and the import, whatever their outcome, as the scheduler triggers the others. It writes under the import mutex, as `import_part` and `reannotate_open_data` do: one StarRocks insert at a time. It can also run by hand. Run config, as the somatic SNV cases DAG: `excluded_tenants` (list of strings, optional, default `$RADIANT_ETL_EXCLUDED_TENANTS`; example `["tenant2"]`) and `task_ids` (list of integers, optional, default empty: limit the run to these QC tasks; example `[71]`).
- **Pipeline and items:** a new `Pipeline.QC_METRICS`, decided through `decision_head` with `move_to_processing=False` (QC does not move case statuses). One item per (case, QC task), its `item_key` the QC task, as somatic SNV keys its items by calling task.
- **Facts:** one query, all tenants: the members of each `quality_control_metrics` task with `aggqc` / `json` documents that has at least one member with no row in `raw_qc_metric` (anti-join), all members of those tasks with a `loaded` flag, since a file is matched to its member only once read; with the member's aliquot and strategy, the task's files, and the item's last journal row. Documents are selected on their type, never on their file name. The `2.1.0-beta.1` tasks are left out: their files have no `schema_version`, so they could never load.
- **Decide (Python):**
  - `run` (`first_run`, as somatic SNV: every run of an item is its first, or a retry after a failure) for an item with one file per member;
  - `blocked` `missing_input` (detail `metrics_json`, naming the member) for a member with no file, and `ambiguous_input` (detail `aliquot`) when two members share an aliquot, since a file names its sample by aliquot;
  - `blocked` `invalid_input` for an item whose last outcome failed on a bad file: it stays blocked, journaled once, until an operator names its task in `task_ids` after fixing the file;
  - `skip` `tenant_excluded` for an excluded tenant.
- **Load and outcome:** for each item decided `run`, the loader reads each file from S3 (a few KB), checks `schema_version` 1.x, matches it to its member by `biosample.id`, normalises it and writes the item's rows in one statement per table, the raw rows last. The outcomes come from reading the facts again after the load, as the import does: an item no longer among them is `succeeded`; one still among them is `failed`, with an `invalid_input` reason when the load found a bad file in it (unreadable, not JSON, other or no `schema_version`, unknown `biosample.id`, a value longer than its column). A bad file loads nothing of its item, journals once, and the run stays green (AC9). A transient S3 or StarRocks error fails the task: the items it did not write are retried at the next run, the ones it wrote are `succeeded`.
- **New reason code:** `invalid_input` (`blocked`), "its {detail} file cannot be loaded". Only the ETL reads the journal (checked in the portal, the MCP and the data QA).
- **Table `raw_qc_metric`** (shared, `STARROCKS_RADIANT_BASE_MAPPING`, with `tenant_code`, like `raw_exomiser` and `raw_gene_coverage`): one row per (QC task, sequencing experiment, section, metric), with `case_id`, a number or a text value, and the section as the file names it. It holds every value of the file, with its source label (AC3) and its nulls (AC4). Its rows, written last, mark a member as loaded.
- **Table `qc_metric`** (per tenant): one row per (QC task, sequencing experiment, canonical key) with a value, with `case_id`, a number or a text value, `source` (`dragen`, `picard` or `qc_pipeline`) and the technical key `strategy` (`wgs` / `wxs`). A key with no value has no row: the API reads it as null, never 0 (AC4). The keys are the POC's (alignment, coverage, WES enrichment, sex, variants and callability, CNV; AC1), plus the pipeline's `sex_check` and `pedigree_validation` verdicts. The GA4GH `aln_metrics` and `variant_metrics` stay in the raw table only, as in the POC.
- **Normalisation:** the POC's rules, ported with their tests: coverage from the genome for WGS, from the capture coverage for WES (strategy from the experiment's `experimental_strategy_code`); Picard first, DRAGEN as fallback; derived values (unique reads, duplicates %, % on target, % off bait, passing CNVs); percentages on 0–100; "NA" as no value. Adapted to v2.1.0: each `dragen_metrics` file type maps to the POC's module; CNV counts come from `qc_metrics.cnv_metrics`, then DRAGEN; AT and GC dropout from Picard only. Kept from the POC: the DRAGEN fallback of `zero_cvg_targets_pct` is the share of target bases with no coverage, Picard's the share of targets; `source` tells them apart.
- **Table `qc_relatedness`** (per tenant): one row per (QC task, sample pair), with both experiments, the expected relationship and relatedness, the measured relatedness, `ibs0`, `ibs2` and the pipeline's `verdict` (AC2). Each pair is listed in both samples' files: one row per pair. A partner that is not a member of the task is skipped and logged.
- **Names and keys:** no `germline__` prefix, since tumor-only cases load too (as `gene_coverage`). Every key starts with the QC task: a QC re-run (a new task) adds its own rows. A loaded task is never loaded again, even when named, as a registered somatic task is never annotated again: the facts' anti-join applies to named tasks too (AC7). The loader writes raw rows only for the members not loaded yet, so a task cut short completes without duplicates. The reader takes the newest QC task of the case.
- **Tables and access:** `raw_qc_metric` is created by the init DAG, and by a migration with an upgrade note in existing deployments, as RAD-315 did for `raw_gene_coverage`. The per-tenant tables are created by the DAG in each tenant it loads (`CREATE TABLE IF NOT EXISTS`, as `radiant-import` prepares its tenants). The ETL's own StarRocks connection writes; the clinical tables are read through the existing JDBC catalog.
- **Statuses:** the load stores the values and the verdicts already in the file. It computes no pass/warning/fail status: the API story does, as RAD-532 does for gene coverage.
- **Source:** quality-control-pipeline v2.1.0 (the pinned revision) and `77d819e` write `schema_version` `"1.0"`, `biosample.id` (the aliquot), `qc_metrics` (`aln_metrics`, `variant_metrics`, `cnv_metrics`, `null` when missing), `pedigree` (`sex_check`, `pedigree_validation`, `inferred_sex`, `relatedness` list) and the raw `dragen_metrics` / `picard_metrics` ([output doc](https://github.com/Ferlab-Ste-Justine/quality-control-pipeline/blob/v2.1.0/docs/output.md)). No JSON Schema exists for the file.

#### Schema

Distributed by `task_id`. `qc_metric` and `qc_relatedness` are primary key tables; `raw_qc_metric` is a duplicate key table (`task_id`, `seq_id`), like `raw_gene_coverage`, since `section` and `metric` exceed the 128 bytes a StarRocks primary key may hold (checked on 4.0.16).

`raw_qc_metric` (shared database), duplicate key (`task_id`, `seq_id`), one row per (`task_id`, `seq_id`, `section`, `metric`):

| Column | Type | Content |
|---|---|---|
| `task_id` | INT | the `quality_control_metrics` task |
| `tenant_code` | VARCHAR(50) | the tenant of the QC task |
| `seq_id` | INT | the sequencing experiment, from `biosample.id` |
| `section` | VARCHAR(128) | the JSON path of the object that holds the metric: `qc_metrics.aln_metrics`, `pedigree`, `dragen_metrics.mapping_metrics`, `picard_metrics.HsMetrics`… |
| `metric` | VARCHAR(512) | the key as the file names it |
| `case_id` | INT | the case of the QC task |
| `value_number` | DOUBLE | a numeric value, else null |
| `value_text` | VARCHAR(1024) | a text value, else null; both null for a JSON `null` (AC4) |

`qc_metric`, key (`task_id`, `seq_id`, `key`):

| Column | Type | Content |
|---|---|---|
| `task_id`, `seq_id`, `case_id` | INT | as in `raw_qc_metric` |
| `key` | VARCHAR(64) | the canonical key (`mean_coverage`, `contamination`, `sex_check`…), or `strategy` |
| `value_number` | DOUBLE | in display units: percentages on 0–100 |
| `value_text` | VARCHAR(1024) | a text value (`strategy`, `ploidy_estimation`, the verdicts) |
| `source` | VARCHAR(16) | `dragen`, `picard` or `qc_pipeline`; null on `strategy` |

`qc_relatedness`, key (`task_id`, `seq_id_a`, `seq_id_b`), with `seq_id_a` < `seq_id_b`:

| Column | Type | Content |
|---|---|---|
| `task_id`, `case_id` | INT | as in `raw_qc_metric` |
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

`raw_qc_metric` (extract, tenant `radiant`):

| task_id | tenant_code | seq_id | section | metric | case_id | value_number | value_text |
|---|---|---|---|---|---|---|---|
| 501 | radiant | 11 | `qc_metrics.aln_metrics` | `pct_reads_mapped` | 1 | 99.2 | |
| 501 | radiant | 11 | `qc_metrics.aln_metrics` | `cross_contamination_rate` | 1 | | |
| 501 | radiant | 11 | `pedigree` | `sex_check` | 1 | | pass |
| 501 | radiant | 11 | `dragen_metrics.mapping_metrics` | `Estimated sample contamination` | 1 | 0.0012 | |

`qc_metric` (extract): the contamination fraction becomes a percentage; the null `cross_contamination_rate` gives no row.

| task_id | seq_id | key | case_id | value_number | value_text | source |
|---|---|---|---|---|---|---|
| 501 | 11 | `strategy` | 1 | | wgs | |
| 501 | 11 | `contamination` | 1 | 0.12 | | dragen |
| 501 | 11 | `mean_coverage` | 1 | 41.3 | | dragen |
| 501 | 11 | `sex_check` | 1 | | pass | qc_pipeline |

`qc_relatedness`: the pair is listed in both the proband's and the mother's file, and loads once.

| task_id | seq_id_a | seq_id_b | case_id | expected_relationship | expected_relatedness | relatedness | ibs0 | ibs2 | verdict |
|---|---|---|---|---|---|---|---|---|---|
| 501 | 11 | 12 | 1 | Parent-child | 0.5 | 0.49 | 12 | 5310 | pass |

`pipeline_journal` for this run: one row `(1, qc_metrics, "501", run, first_run)`, then `(1, qc_metrics, "501", succeeded)`.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | new QC metrics DAG and its doc, facts query, new pipeline and reason code, decision and outcome rules, case scheduler, table mapping, init DDL and migration of the shared raw table, upgrade note, tests | new / modified |

The portal and the MCP need no change: neither reads the new tables nor the journal. The MCP CI checks only the tables its catalog already lists.

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Load the per-sample QC metrics | etl | DDL and migration of `raw_qc_metric`, new DAG (facts, decide, journal, load under the import mutex, outcome), `Pipeline.QC_METRICS` and `invalid_input`, case scheduler trigger, DAG doc, upgrade note, unit and integration tests | — | yes (new tables, no reader) |

No Labels or UX task: nothing is shown to users.

## Merge and rollout order

1. etl: run the migration in the base database (`raw_qc_metric`), then deploy. Without it, the facts query fails at each scheduler run. The per-tenant tables are created by the DAG.
2. etl: unpause `radiant-import-qc-metrics`. Airflow pauses a new DAG, and the case scheduler waits for it: paused, it holds back every later scheduler run.
3. etl: the first scheduler run (or a manual run) loads every QC task registered since RAD-153, except the `2.1.0-beta.1` ones (AC8). Check the row counts and the `qc_metrics` journal rows on QA.

No feature flag. The backfill needs no script: the facts pick up every task with a member not in `raw_qc_metric`.

## Test strategy

### etl

- **AC1, AC2, AC3, AC4, AC5:** integration test on the seeded DRAGEN trio and a test-local tumor-only case, with synthetic `metrics.json` files on the local S3: raw and canonical rows per member, nulls kept in the raw table and absent from `qc_metric`, relatedness rows per pair, none for the tumor.
- **AC1, AC3:** unit tests of the normalisation, ported from the POC on v2.1.0 inputs: WGS and WES, Picard over DRAGEN, derived values, units.
- **AC6:** the case scheduler test checks the DAG follows the QC cases DAG and the import, whatever their outcome.
- **AC7:** a second run finds no task left to load and leaves the row counts unchanged; a second QC task of the same case adds its rows.
- **AC8:** the facts test: tasks with files and a member not in `raw_qc_metric` are picked up; a loaded task and a `2.1.0-beta.1` task are not.
- **AC9:** unit tests of the parsing (no or other `schema_version`, broken file, oversized value) and of the decision (`missing_input`, `ambiguous_input`, `invalid_input` carried over, unblocked when named); integration test that a bad file loads nothing of its item, journals `failed` then `blocked` once, and leaves the other items loaded and the run green.

### QA (manual)

- **AC1, AC2, AC8:** after the first load in QA, compare one real trio's loaded values with the MultiQC report of the same task, and read the `qc_metrics` rows of `pipeline_journal`.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient or identifying data: relatedness and sex check can reveal a non-paternity or a sex mismatch | `qc_metric` and `qc_relatedness` go to the tenant database only, under the same access as the case. A relatedness pair is kept only when both samples are members of the QC task. `raw_qc_metric` sits in the shared database, which the portal's `sr_access_shared` lets every tenant user read, as it already does for `raw_exomiser` and `raw_gene_coverage`: the same exposure as the existing raw tables, accepted in the review. |
| Genomic formats or data: no formal schema, nulls, platform-dependent sections | The load checks `schema_version` 1.x per file and journals any other as `invalid_input` (AC9). Every value keeps its source label in `raw_qc_metric` (AC3); nulls never become 0 (AC4). The normalisation reads the platform-dependent sections by strategy, with the POC's tests. |

## Frozen scope

### all

- API and UI (separate stories). Gene coverage (RAD-315).
- Old QLIN cases and their `QC_report.json`.
- The pass/warning/fail status of each metric and its thresholds: the API story.

### etl

- No change to the QC pipeline, its pin, or how the QC outputs are registered.
- Files of the `2.1.0-beta.1` QC tasks (no `schema_version`): not loaded.
- The rows of a QC task removed from the clinical model stay: a separate ticket if needed.
- The POC's MultiQC archive and QLIN `QC_report.json` parsers: not ported.
- QC metrics do not hold a case back from `in_progress` (`READINESS_PIPELINES` unchanged).

## Open questions

### etl

- **Portal side of the POC:** only the ETL side of `poc/gene-coverage` is pushed (2026-12-08). Proposal: ask Jeremy Costanza to push it, to check the canonical keys against what the API story will read.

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
| 2026-12-10 | Review of the first implementation (radiant-portal-pipeline#400): use the pipelines' facts → decide → journal pattern instead of an ad hoc discovery; a bad file must not fail every run | — | Jeremy Costanza, pending |
