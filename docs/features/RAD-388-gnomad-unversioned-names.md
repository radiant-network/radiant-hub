# RAD-388: Remove the gnomAD version from field, column and table names

## Story

- **Link:** [RAD-388](https://ferlab-crsj.atlassian.net/browse/RAD-388)
- **Assigned reviewer:** jecos
- **Status:** Approved
- **Branches:** one per sub-task, named after its key (to create): etl, api and mcp (task 1), ui (task 2)
- **Acceptance criteria (ticket, 2026-12-01):**
  1. No gnomAD identifier contains `v3`, except the API alias, the legacy Iceberg table, the migration and old design docs. The plan adds the legacy StarRocks view (see open questions).
  2. The API returns `gnomad_af` and a deprecated `gnomad_v3_af` for one release. Filter and sort accept both keys.
  3. A PostgreSQL migration changes `gnomad_v3_af` to `gnomad_af` in saved filters.
  4. After the StarRocks migration, the `DESC` output of each table matches its init DDL.
  5. Swagger files and clients are regenerated.
  6. The MCP SQL, field lists and agent text use `gnomad_af`. No agent text says "gnomAD v3".
  7. Labels do not change.
  8. All tests pass.

## Chosen approach

**Summary:** rename in place with no data change: StarRocks table `gnomad_genomes_v3` → `gnomad_joint`, column and API field `gnomad_v3_af` → `gnomad_af`, external frequency cohort `"gnomad_genomes_v3"` → `"gnomad_joint"`, with a deprecated `gnomad_v3_af` alias in the API for one release.

### etl

- **Rename:** the gnomAD table and the `gnomad_v3_af` column of `snv__staging_variant`, `snv__variant` and `snv__variant_partitioned`, in the init DDL, the open data insert, the SNV inserts and re-annotation, the table mapping and the data QA.
- **Migration:** a manual script, once per database, in the format of the RAD-15 one: in the base database, `ALTER TABLE … RENAME` for `gnomad_genomes_v3` and `RENAME COLUMN` for `snv__staging_variant`; in every `{tenant}_tenant`, `RENAME COLUMN` for `snv__variant` and `snv__variant_partitioned`. [StarRocks docs](https://docs.starrocks.io/docs/sql-reference/sql-statements/table_bucket_part_index/ALTER_TABLE/), 3.3.2+.
- **Legacy view:** the migration then creates a view `gnomad_genomes_v3` on `gnomad_joint` in the base database (`CREATE VIEW IF NOT EXISTS`, so a re-run is safe), so the readers of the old table name keep working: the RAD-70 ACMG POC, ad hoc queries, and the old portal backend until its deploy. For that backend it saves only the transcript report and the external frequencies: its SNV lists and variant header read the `gnomad_v3_af` column, which keeps its name in no table and breaks at the migration. Non-admin users read it only with the Ranger view policy of task 1b (see portal backend). Not in the init DDL: new deployments have no legacy reader. The alias-removal ticket drops it.
- **Column position:** the rename keeps it, which the positional SNV inserts need. The post-check compares `DESC` with the init DDL (AC 4).
- **Upgrade note:** the DAGs to pause, then the migration, before the deploy.
- **Unchanged:** the legacy Iceberg table `gnomad_genomes_v3` and its source key, which really hold v3. The `open_data_release` journal is keyed by source name (`gnomad_joint`). No view reads the `gnomad_v3_af` column.
- **Readers:** the portal backend and the MCP, both in the same rollout window.

### portal (backend)

- **Rename:** the field, the table reference and the SQL of the SNV occurrences, the variant overview, the external frequencies and the transcript report.
- **Alias:** `gnomad_v3_af` stays for one release, with the same value as `gnomad_af`.
  - Responses: both keys in the 5 payloads that return it (variant overview, germline and somatic occurrences, and their expanded forms), the old one marked deprecated in Swagger.
  - Filter, sort and statistics: a second numeric field definition that maps `gnomad_v3_af` to the `gnomad_af` column, through the existing field alias mechanism, in the same field lists. The current UI's gnomAD facet is numeric and reads its range from statistics.
- **PostgreSQL migration:** replaces the key `gnomad_v3_af` with `gnomad_af` in `saved_filter.queries` (AC 3) and in `user_preference.content` (saved table layouts hold the column id). Idempotent, applied at backend startup. It ships in the UI PR (task 2): the stored keys must switch when the UI switches, not before.
- **Cohort link:** the frontend code that reads the cohort value (the gnomAD link and its translation key) changes in this PR, since the cohort value has no alias.
- **Ranger view policy:** `BootstrapMaskingPolicies` adds `sr_access_shared_gnomad_legacy_view`, through `EnsureViewAccessPolicy`: SELECT on the view `gnomad_genomes_v3` of the base database only, for the same roles as `sr_access_shared`.
  - Why: users read StarRocks under their own JWT, through the mysql-proxy, so Ranger decides. In Ranger, `table` and `view` are sibling resources and one policy cannot cover both. The base database has only `sr_access_shared`, a table policy, so no user can read a view there. The `auth` database and each tenant already have a `*_views` companion for this reason.
  - Proof, on the local stack (2026-12-02): as `cbtn-lab`, a non-admin demo user, a view on `gnomad_genomes_v3` in the base database gives `Access denied; you need (at least one of) the SELECT privilege(s) on VIEW`, while the table returns its rows. With this policy added, the view returns the same rows.
  - Why one view, not `*`: the base database also holds the ETL's pipeline views (`case_member`, `current_experiment`, `pipeline_case`…), which read the clinical catalog of every tenant, with no tenant filter and no PII mask. Proof, on minikube (2026-12-09): with a policy on `*`, a non-admin tenant user reads `case_member`, `current_experiment` and `pipeline_case`, while the catalog table itself stays denied. The alias-removal ticket drops the policy with the view.
  - Applied by `cmd/refresh-tenants`, not by the API: it needs the Ranger admin credentials (see rollout).
- **Generated:** Swagger, TS and Python clients (AC 5).
- **Test copies:** the hand-made StarRocks DDL copies, the fixtures and the seed scripts.

### portal (frontend)

- **Rename:** the SNV table columns, the facets of the 4 portal configs, the sliders, the interpretation dialogs and the variant page read `gnomad_af`.
- **Translations:** the keys follow the field names. The labels stay the same (AC 7).
- **Cypress:** the SNV table and facet page objects, and the shared test data.

### mcp

- **SQL:** the curated queries and the schema catalog read `gnomad_af`. The output field `partner_gnomad_v3_af` becomes `partner_gnomad_af`.
- **Field lists:** they mirror the backend, which the CI checks exactly. During the alias release, the sortable list holds both keys.
- **Agent text:** the rare-variant rule, the tool descriptions, the tool docs and the LibreChat agent say "gnomAD AF", with no version (AC 6).

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | open data and SNV variant SQL, init DDL, table mapping, data QA, migration script, upgrade note | modified / new |
| portal (backend) | SNV and variant fields, repository SQL, field alias, Ranger view policy of the base database, Swagger, generated clients, test copies, seed, cohort link, PostgreSQL migration (in the UI PR) | modified / new |
| portal (frontend) | SNV tables, facets, sliders, dialogs, variant page, translation keys, stories, Cypress page objects | modified |
| mcp | curated queries, schema catalog, API field lists, agent text | modified |

## Tasks

One sub-task per component, one PR each. Cypress shares the UI sub-task and PR.

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1a | Rename the gnomAD schema in the ETL | etl | DDL, SQL, mapping, data QA, StarRocks migration, upgrade note | — | no: one rollout window with 1b and 1c |
| 1b | Rename the gnomAD field in the API | api | fields and alias, repository SQL, Ranger view policy, Swagger and clients, test copies, seed, cohort link | — | no: same window |
| 1c | Rename the gnomAD field in the MCP | mcp | SQL, schema catalog, field lists, agent text | 1a and 1b merged (CI) | no: same window |
| 2 | Rename the gnomAD fields in the UI | ui, cypress, api | UI, Cypress page objects and test data, PostgreSQL migration | Task 1 deployed | yes, once task 1 is deployed |
| — | Remove the `gnomad_v3_af` alias and the legacy view | api, mcp, etl | follow-up ticket, runs the PostgreSQL replace again, drops the view once RAD-70 reads `gnomad_joint` | Task 2 released | yes |

How the split was made: a PR must be safe to merge and deploy alone, so the line falls where a compatibility layer exists.

- **StarRocks has one for the table, none for the column.** The legacy view keeps the old table name readable. A column cannot keep its old name, so every reader of `gnomad_v3_af` (ETL, portal backend, MCP) breaks at the migration: they form one task, deployed in one window.
- **The API has one: the alias.** The current UI works unchanged against the new backend. The UI rename, about 20 files of renaming, gets its own PR and its own review.
- **The cohort value has none.** Its only reader in the UI ships in the backend PR, so the two portal PRs need not merge at the same moment.
- **Stored user data follows the UI.** Saved filters and layouts hold the key the UI knows. Migrated at task 1, the current UI would no longer show them in the gnomAD facet and would reset the column's position and size. Migrated at task 2, they switch with the UI and include the filters saved during the alias period.
- **Cypress goes with the UI:** its page objects follow the UI column ids, and the alias keeps them working until then.

No UX task. No Labels task: no label changes.

## Merge and rollout order

On QA, a merge to `main` deploys the portal and the MCP, so the window opens with the backend merge. The ETL image is built and loaded by hand. Before the StarRocks migration, the new ETL, backend and MCP fail; after it, the old ones.

**Task 1 on QA**

1. Merge the ETL PR the same day, just before the window, and tell the team: an ETL image built from `main` now carries the rename. Build the image, but do not load it yet.
2. Announce the QA window: SNV lists, variant pages and transcript reports are down from step 4 to step 6, MCP rare-variant queries until step 7.
3. Pause `radiant-import`, `radiant-import-open-data` and `radiant-reannotate-open-data`, and wait for the running jobs. Otherwise an import fails mid-run.
4. Merge the portal backend PR, which deploys QA, and wait for the new backend to be up. If the build or the deploy fails, stop here: StarRocks is untouched and the old backend still works.
5. Run `cmd/refresh-tenants` from `main`, which creates the Ranger view policy. Without it, users cannot read the legacy view. It is idempotent and harmless before the view exists.
6. Run the StarRocks migration, on the base database then every tenant.
7. Re-run the MCP PR CI (it checks against ETL and portal `main`), merge it, and wait for its deploy.
8. Load the ETL image, unpause the DAGs and run the Cypress nightly.
9. Open portal branches merge `main`. Otherwise their Ferlease fails on SNV lists (not verified, see open questions).

**Task 1 in prod** (nothing deploys on its own)

10. Announce the window, run `cmd/refresh-tenants` from the release that carries task 1b, pause the three DAGs, run the StarRocks migration, deploy the ETL, the portal backend and the MCP right away, then unpause the DAGs.

**Rollback:** the data does not change, so dropping the legacy view and renaming back (`gnomad_joint` → `gnomad_genomes_v3`, `gnomad_af` → `gnomad_v3_af`) restores the old schema. The Ranger view policy can stay: it names only the legacy view. On QA, revert the portal and MCP PRs as well, since QA follows `main`. In prod and for the ETL, redeploy the previous images.

**Task 2**

11. Its merge deploys QA. In prod, it ships with the next portal release, after step 10. The backend applies the PostgreSQL migration at startup. Before task 1, the UI's `gnomad_af` filter and sort would get a 400.

No backfill and no feature flag: the data does not change.

## Test strategy

### etl

- **AC 4, 8:** unit tests on the table mapping. A StarRocks integration test runs the open data and SNV inserts on the new DDL. On QA, the migration post-check.

### portal (backend)

- **AC 2:** handler and repository tests: both keys in the responses, equal. Filter, sort and statistics by either key read the same column.
- **AC 3 (task 2):** migration test on a saved filter and a table preference: the old key is replaced, the rest is unchanged.
- **AC 5:** the Swagger diff shows the renames and the deprecated fields.
- **Compatibility:** the current UI builds and its tests pass against the regenerated client.
- **Ranger view policy:** the `BootstrapMaskingPolicies` test asserts `sr_access_shared_gnomad_legacy_view` (base database, the view `gnomad_genomes_v3` and no other, the shared roles).

### portal (frontend)

- **AC 7:** the table settings browser tests check the same labels under the new column ids. The cohort link unit test covers `gnomad_joint`.
- **AC 7:** Cypress: the existing SNV table and facet specs, with updated page objects, prove the column and the filter. No new spec.
- **AC 1:** after task 2, a grep for `gnomad_v3` and `gnomad_genomes_v3` lists only the exceptions.

### mcp

- **AC 6:** unit tests, and the CI checks of the catalog and field lists against ETL and portal `main`. A grep finds no "gnomAD v3" in the agent text.

### QA (manual)

- **AC 2, 7:** after the window, with the current UI: a saved gnomAD filter shows in the facet and applies, the facet shows its range, a saved table layout keeps the gnomAD column with its position and size, and the public cohorts table keeps its label and gnomAD link.
- **AC 6:** one MCP rare-variant query on one case.
- **Legacy view:** a non-admin user reads `gnomad_genomes_v3` through the MCP, as the RAD-70 POC does.
- **AC 3, 7:** after task 2: the same checks on the migrated filters and layouts, including a filter saved during the alias period.

## Risks and coverage

The story checks no business risk. The technical risks of the rename are covered by the rollout order and the alias.

## Frozen scope

### all

- The legacy Iceberg table, its source key and the legacy/contract switch.
- The choice of gnomAD callset.
- Old design docs and specs: historical, left as they are.
- No alias on the renamed column in StarRocks and none on the cohort value.
- No re-annotation.

### portal (frontend)

- Labels and their translations.
- Table layouts kept only in the browser cache: no migration. After task 2, a user with no server-side layout gets the default layout again, as for any renamed column.

## Open questions

### story / product

- **Components:** the ticket has `api` and `etl`. Proposal: add `ui`, `cypress` and `mcp`.
- **Sub-tasks:** the four sub-tasks (etl, api, mcp, ui with cypress) are to be created under RAD-388. Their keys set the branch names.
- **`user_preference` migration:** not in the ticket. Proposal: include it.
- **Saved-filter migration timing:** the ticket runs it in the window. The plan runs it with task 2 (see Tasks). Proposal: confirm with the PO and update the ticket's rollout.

### etl

- **StarRocks version:** `RENAME COLUMN` needs 3.3.2+. QA runs 4.0.16. Check prod before its window.
- **`shared_data` mode:** try `RENAME` and `RENAME COLUMN` on a scratch table on QA before the window.
- **Window duration:** a rename is metadata-only, so minutes are expected. On QA, the portal build and deploy and the MCP CI set it. Measure the migration on QA and announce the prod window from it.
- **Order with RAD-70:** its StarRocks load of the RAD-433 columns touches the same table and insert. Proposal: RAD-388 goes first, and RAD-70 writes and reads `gnomad_joint`. Its ACMG POC keeps working through the legacy view until then; the view does not show the columns added later.
- **Legacy view and AC 1:** the view name keeps `v3` until the follow-up ticket. Proposal: add it to the AC 1 exceptions in the ticket.

### portal (backend)

- **Ferleases:** confirm that the previews read QA's StarRocks (rollout step 9).
- **`refresh-tenants` on QA and prod:** it needs the StarRocks root and Ranger admin credentials. Confirm who runs it at steps 5 and 10.
- **Migration number:** the next number may collide with another open branch. Renumber at merge if needed.
- **Prod deploy:** confirm that the portal and the MCP reach prod by release only, not on merge.

## Approval

| | |
|---|---|
| Reviewer | jecos |
| Date | 2026-12-08 |
| Plan review duration | … min |
| Decision | Approved with adjustments (legacy StarRocks view added) |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| 2026-12-09 | The Ranger view policy on `*` of the base database also opened the ETL's pipeline views, which read the clinical catalog of every tenant (seen on minikube). Scoped to the legacy view `gnomad_genomes_v3`, renamed `sr_access_shared_gnomad_legacy_view`. | — | pending |
