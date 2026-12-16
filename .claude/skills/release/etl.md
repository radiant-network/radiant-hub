# ETL release

- **Release:** release-please keeps the release PR open. Read the upgrade guide at the end of its description (`make upgrade-guide FROM=<vA> TO=<vB>` for skipped releases), re-run the `release-gate` check, then merge. The tag builds the images. Details: `etl/README.md`, "To release".
- **Infra PR:** `ETL_VERSION` in `kubernetes-manifests/fluxcd/airflow.yml` drives the DAG sync and the 5 ETL images. Nextflow configs in `apps/nextflow/` are not synced from QA: port QA changes by hand, keep the prod-only pod settings.
- **Upgrade guide:** run each `before`/`after` action in order, with a go-ahead each. Number them in a checklist in the working folder and mark them done or deferred (an action that waits for a portal release).

## Re-running the pipelines, one import part at a time

When the guide asks for a re-annotation (new pipeline revision, new annotation):

1. `scripts/cases-by-part.sql` (StarRocks, read-only): the case IDs of each part, and checks that each part is a clean batch.
2. `scripts/portal-delete-annotation-tasks.sql` (portal Postgres): copy it per part, replace `<case_ids>`. The user runs checks 1a, 1b, 1c and pastes the counts, then the transaction, compares its counts with 1a, then `COMMIT`. `radiant-import` stays paused until the part's new CNV annotation tasks are registered.
3. Unpause the case scheduler, follow the Nextflow runs. Reports: `s3://$NEXTFLOW_OUTPUTS_BUCKET/{snv,cnv,somatic-snv}/<run>/pipeline_info/` (they hold sample IDs).
4. Import the part, then the next one.

## Data integrity tests

After the import, the data QA DAG runs the dbt tests. Known causes:

| Failing test | Usual cause | Action |
|---|---|---|
| HPO parents / alt_ids | open data not refreshed | `radiant-import-open-data` with `force_import` |
| `filter_partitioned` orphan | `snv__consequence` is shared: somatic (Ensembl VEP) and germline (vep-rs) overwrite each other | RAD-641 |
| comphet orphan pairs | slivar `het_side` is family-level, a weak sample call pairs | bioinfo fix, per-sample `hq1` |
| CDS position | rare vep-rs rows | report to bioinfo |

StarRocks rejects correlated `EXISTS`: write triage queries with joins. Tenant tables live in `<tenant>_tenant` (`qlin_tenant.snv__variant`); the somatic occurrence has `tumor_seq_id`, not `seq_id`. Print counts only.
