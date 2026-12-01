# RAD-388: Remove the gnomAD version from field, column and table names

## Story

- **Link:** [RAD-388](https://ferlab-crsj.atlassian.net/browse/RAD-388)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branches:** one per sub-task (see Tasks), sub-task keys to create: `feat/rad-<sub1>-gnomad-unversioned-names` (etl, portal, mcp), `feat/rad-<sub2>-gnomad-ui-names` (portal)

## Chosen approach

**Summary:** rename in place, with no data change. The ETL renames the StarRocks table and columns with `ALTER TABLE … RENAME [COLUMN]`, which keeps the column position that the positional inserts need. The portal renames its fields and keeps `gnomad_v3_af` as a deprecated alias for one release, in the responses, filters and sort. A PostgreSQL migration rewrites the saved filters and the table preferences. The MCP switches its SQL, field lists and agent text. Everything that reads StarRocks ships in one window. The UI rename follows in its own PR, protected by the alias.

| Current | New |
|---|---|
| StarRocks table `gnomad_genomes_v3` (base database) | `gnomad_joint` |
| Mapping key `starrocks_gnomad_genomes_v3` | `starrocks_gnomad_joint` |
| Column `gnomad_v3_af` in `snv__staging_variant`, `snv__variant`, `snv__variant_partitioned` | `gnomad_af` |
| API field `gnomad_v3_af` | `gnomad_af`, plus the deprecated `gnomad_v3_af` for one release |
| External frequency cohort `"gnomad_genomes_v3"` | `"gnomad_joint"` |
| Go `GnomadV3Af/Ac/An/Hom`, `GnomadGenomesV3Table`, `GnomadV3AfField` | `GnomadAf/Ac/An/Hom`, `GnomadJointTable`, `GnomadAfField` |
| MCP output field `partner_gnomad_v3_af` | `partner_gnomad_af` |

Labels do not change ("gnomAD 4.1.0", "gnomAD 4.1.0 Joint"). Translation keys follow the field names. The labels they carry stay the same.

### etl

- **DDL and SQL:** `init/gnomad_create_table.sql`, `gnomad_insert.sql`, the three `snv_*variant*_create_table.sql`, `snv_staging_variant_insert.sql`, `snv_staging_variant_reannotate.sql`, `snv_variant_insert.sql`.
- **Mapping:** `starrocks_gnomad_genomes_v3` becomes `starrocks_gnomad_joint` in `radiant_tables.py`. The Iceberg key `iceberg_gnomad_joint` and its legacy table `gnomad_genomes_v3` (`ICEBERG_OPEN_DATA_PRE_CONTRACT_MAPPING`) stay as they are: that table really holds v3.
- **Unchanged:** `open_data_release` is keyed by the Iceberg source (`gnomad_joint`), so it needs no change. No view reads the gnomAD columns.
- **Data QA:** `sources/gnomad_genomes_v3.yml` → `gnomad_joint.yml`, the test names, `tests/gnomad_genomes_v3__validate_allele_counts.sql`, and the comment in `sources/snv_variant.yml`.
- **Migration:** `migrations/RAD-388_gnomad_unversioned_names.sql`, run by hand once per database (the RAD-15 format):
  - Base database: `ALTER TABLE gnomad_genomes_v3 RENAME gnomad_joint`, then `ALTER TABLE snv__staging_variant RENAME COLUMN gnomad_v3_af TO gnomad_af`.
  - Each `{tenant}_tenant`: the same `RENAME COLUMN` on `snv__variant` and `snv__variant_partitioned`.
  - Post-checks: the `DESC` output of each table matches its `init/*.sql` (same position), and `SHOW TABLES` lists `gnomad_joint`.
  - Not re-runnable: a second run fails on the missing old name, which is harmless.
- **Upgrade note:** `upgrade-notes/RAD-388.yaml`, `when: before`, with the DAGs to pause and the migration as the step.
- **Tests:** `test_radiant_tables.py` and `test_open_data.py` (the mapping keys). The legacy Iceberg assertions stay.

### portal (backend)

- **Rename:** Go types, field and table vars, the repository SQL (`variants.go`, `germline_snv_occurrences.go`, `somatic_snv_occurrences.go`, `transcript_report.go`), and the cohort value in `VariantExternalFrequencies`.
- **Deprecated alias, one release:**
  - Responses: the 5 structs that return `gnomad_v3_af` (variant overview, germline and somatic occurrence, and their expanded forms) also return `gnomad_v3_af`, with the same value as `gnomad_af`. Swagger marks it `deprecated`.
  - Filter and sort: a second `Field` with `Name: "gnomad_af"`, `Alias: "gnomad_v3_af"`, filterable and sortable, not selectable. Lookup goes through `GetAlias()`, so both keys resolve to the same column.
- **PostgreSQL migration** `000048_rename_gnomad_v3_af.up.sql`, in one transaction:
  - `saved_filter.queries`: the field key `"gnomad_v3_af"` becomes `"gnomad_af"`.
  - `user_preference.content`: the column id `gnomad_v3_af` in `columnOrder`, `columnVisibility`, `columnSizing` and `columnPinning`. The ticket does not list this one; without it, the gnomAD column drops out of every saved table layout.
  - Done as a text replace on `"gnomad_v3_af"` in the jsonb, limited to the rows that contain it. Running it twice changes nothing.
- **Generated:** `make doc`, then the TS and Python clients.
- **Cohort link (frontend files, in this PR):** `getCohortUrl` in `components/lib/external-links.ts` and its test, and the `public_cohorts.gnomad_genomes_v3` translation key (`en.json`, `fr.json`) go to `gnomad_joint`. They read the cohort value, which has no alias (see Tasks).
- **Test data:** `test/data/sql/gnomad_genomes_v3.sql` → `gnomad_joint.sql`, the `snv__variant*.sql` DDL copies, the `snv__variant.tsv` headers, and the seed scripts (`build_seed.py`, `starrocks_schema.sql`, `qa_loci_export.sql`).

### portal (frontend)

- **Fields:** `gnomad_af` in the germline and somatic SNV table settings (column id and accessor), the sliders, the interpretation dialogs, `germline-frequency-section`, `slider-variant-details-card` and `most-deleterious-consequence-card`.
- **Facets:** `key` and `translation_key` in the 4 `portal-config.ts` files.
- **Translations:** the `gnomad_v3_af*` keys become `gnomad_af*` in `en.json` and `fr.json`. The values stay.
- **Stories and mocks:** `cells-mock.tsx`, `api-occurrence.tsx` and the slider stories.

### cypress

- `apiField` in `CaseEntity_Variants_Facets.ts` and `CaseEntity_Variants_SNV_Table.ts`, and `field` in `globalData.js`.
- The reference saved filters (`cypress/fixtures/reference-saved-filters.json`) if they use the key.

### mcp

- **SQL** that reads StarRocks: `queries/{hits,carriers,charts}.py`, `schema_catalog.py` (columns, descriptions, examples). Output field `partner_gnomad_v3_af` → `partner_gnomad_af`.
- **Field lists:** `api_fields.py` mirrors the backend. `test_api_fields.py` compares the sortable fields exactly, so during the alias release the list holds both `gnomad_af` and `gnomad_v3_af`. Filters and examples use only `gnomad_af`.
- **Agent text:** `RARE_DEFINITION` and the comment in `domain/rules.py`, the tool docstrings (`cohort.py`, `occurrences.py`, `charts/{lollipop,venn}.py`), `docs/tools.md`, `librechat-local/agent-radiant-case.md`. "gnomAD v3 AF" becomes "gnomAD AF". No text names a version.
- **Tests:** `test_cohort.py`, `test_hits.py`, `test_occurrences.py`.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | open data and SNV variant SQL, init DDL, `radiant_tables.py`, data QA, unit tests | modified |
| etl | `migrations/RAD-388_*.sql`, `upgrade-notes/RAD-388.yaml` | new |
| portal (backend) | types, repository SQL, field definitions (plus the deprecated alias), test data, seed scripts | modified |
| portal (backend) | PostgreSQL migration `000048` | new |
| portal (generated) | `backend/docs/`, `frontend/api/`, `cli/python/` | regenerated |
| portal (frontend), backend PR | cohort link (`external-links.ts`, its test, the `public_cohorts` translation key) | modified |
| portal (frontend), UI PR | SNV tables, sliders, dialogs, facets in the 4 portal configs, translation keys, stories | modified |
| portal (cypress) | page objects, `globalData.js`, reference saved filters | modified |
| mcp | queries, schema catalog, API field lists, agent text and docs, unit tests | modified |

## Tasks

Two sub-tasks of RAD-388, one branch each (the `git` rule). The alias removal is a separate follow-up ticket.

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Rename the gnomAD schema, API and MCP | etl, api, mcp | **etl:** DDL, SQL, mapping, data QA, tests, migration, upgrade note.<br>**portal backend PR:** types, SQL, fields and alias, PostgreSQL migration, test data, seed, Swagger, clients, cohort link.<br>**mcp:** SQL, catalog, field lists, agent text, tests | — | no: its three PRs ship in one rollout window |
| 2 | Rename the gnomAD fields in the UI | ui, cypress | **portal UI PR:** tables, facets, sliders, dialogs, shared components, translation keys, stories, Cypress POM and fixtures | Task 1 merged (branched from task 1's portal branch until then) | yes, once task 1 is deployed |
| — | Remove the `gnomad_v3_af` alias (follow-up ticket) | api, mcp | the alias field, the deprecated response key, `gnomad_v3_af` in the MCP field lists | Task 2 released | yes |

### How the split was made

The rule: a PR must be safe to merge and deploy on its own, and the line falls where a compatibility layer exists.

- **StarRocks has no compatibility layer.** After `RENAME`, StarRocks cannot add a column under the old name, so every reader of the table and the column breaks at the migration: ETL, portal backend, MCP. They form one task, with the same branch in the three repos and one rollout window. Splitting them would not remove the coupling, only hide it.
- **The API has one: the `gnomad_v3_af` alias.** The regenerated client keeps the deprecated field, and the old filter and sort keys still resolve. So the current frontend works unchanged against the new backend, and the UI rename can be its own PR, reviewed alone and merged later.
- **The cohort value has none.** `"gnomad_genomes_v3"` becomes `"gnomad_joint"` with no alias, and the frontend reads it (`getCohortUrl`, the `public_cohorts` translation key). Those three small changes go in the backend PR, so the backend never ships without them. Merging both portal PRs at the same moment is not needed, and a release cut between the two merges stays safe.
- **Size:** the UI PR is about 20 files of mechanical renaming, and the backend PR carries the logic (alias, migrations, SQL). Separate PRs let each one get the review it needs.
- **Cypress goes with the UI PR:** its `apiField: 'gnomad_v3_af'` keeps working through the alias until then, and the POM follows the UI column ids.

No UX task. No Labels task: no label changes.

No UX task. No Labels task: no label changes.

## Merge and rollout order

Merge: task 1 (etl → portal backend PR → mcp), then task 2 (portal UI PR). The MCP CI checks its catalog against ETL `main` and its field lists against portal `main`. So the MCP PR stays red until the ETL and the portal backend are merged, and MCP `main` is red between the ETL merge and the MCP merge. Merge the three task 1 PRs the same day. Task 2 merges whenever it is approved.

The StarRocks rename breaks the old readers at once. Steps 1 to 4 happen in one window, QA first, then prod:

1. Pause `radiant-import`, `radiant-import-open-data`, `radiant-reannotate-open-data`, and check that no run is in progress.
2. Run the StarRocks migration (base database, then every tenant).
3. Deploy the ETL, the portal (backend PR) and the MCP. The backend runs the PostgreSQL migration at startup.
4. Unpause the DAGs.
5. Run the Cypress nightly on QA.
6. Later, with any portal release: task 2. Nothing to do on the data.

If the order is broken:

| Missing | Effect |
|---|---|
| StarRocks migration before the new ETL | Every import fails on the unknown table or column. The open-data refresh reports `gnomad_joint` as missing. |
| StarRocks migration before the new backend | Every SNV list, variant overview and transcript report returns 500. |
| New MCP after the migration | The rare-variant filters and the curated queries of the MCP fail. |
| Cohort link outside the backend PR | The public cohorts table shows the raw key with no gnomAD link (cohort value, no alias). That is why it is in the backend PR. |
| Task 2 deployed before task 1 | The UI sends `gnomad_af`, which the old backend does not know: the gnomAD filter and sort return 400. Task 2 merges after task 1. |

## Test strategy

### etl

- **AC 1, 4:** unit tests on the mapping. A StarRocks integration test runs the open data insert and the SNV inserts on the new DDL. On QA, the migration's `DESC` post-check against `init/*.sql`.

### portal (backend)

- **AC 2:** handler and repository tests: the responses carry `gnomad_af` and `gnomad_v3_af`, equal. Filter and sort by each key give the same SQL (`repositories_test.go`).
- **AC 3:** a migration test: a saved filter and a table preference with `gnomad_v3_af` come out with `gnomad_af`, and the other keys stay the same.
- **AC 5:** the Swagger diff shows the renames plus the deprecated fields, and the clients regenerate.
- **Cohort link:** unit test on `getCohortUrl('gnomad_joint', …)`.
- **Compatibility:** the current frontend's tests and build pass against the regenerated client, untouched apart from the cohort link.

### portal (frontend)

- **AC 7:** the table settings browser tests assert the same labels and tooltips under the new id.
- **AC 1:** after task 2, `git grep -i -E "gnomad_?v3|gnomad_genomes_v3"` lists only the exceptions of the AC.

### mcp

- **AC 6:** the unit tests and the CI catalog check against the ETL and portal `main`. A grep for "gnomAD v3" in the agent text returns nothing.

### QA (manual)

- **AC 3, 7:** on QA after the window, with the current UI: a saved filter on gnomAD still applies, a saved table layout still shows the gnomAD column, and the public cohorts table keeps its label and gnomAD link.
- **AC 6:** one MCP query on rare variants for one case.
- **AC 7:** on QA after task 2: the same labels on the SNV tables, the facets, the slider and the variant page.
- The Cypress nightly passes after each task.

## Risks and coverage

| Risk | How it is covered |
|---|---|
| Interoperability: breaking rename of a StarRocks table and column, an API field and an enum value | Single window for every StarRocks reader (task 1). Deprecated alias on the API field for the current UI, open browser tabs, the MCP and `radiant_python` scripts. Each boundary checked with the `impact` skill before the PRs. |
| Ferlease previews on QA: open portal branches still select `gnomad_v3_af` | They fail on SNV lists after the QA migration, and no API alias helps. Announce the QA window, and have open branches merge `main` once the task 1 portal PR is merged. |
| User data: saved filters and table layouts keyed by the old name | PostgreSQL migration on both tables, with a test. |

## Frozen scope

### all

- The legacy Iceberg table `gnomad_genomes_v3`, the `iceberg_gnomad_joint` key and the legacy/contract switch.
- The choice of gnomAD callset.
- Old design docs and old specs (`etl/design/SJRA-1811-*`, `docs/features/RAD-1-*`, `RAD-41-*`): historical, left as they are.
- No alias in StarRocks (StarRocks cannot add a column with the old name after a rename) and no alias on the cohort value: the frontend code that reads it ships in the backend PR.
- No re-annotation: the data does not change.

### portal

- Labels and their translations.

## Open questions

### story / product

- **Reviewer:** TBD.
- **Components:** the ticket has `api` and `etl`. Proposal: add `ui`, `cypress` and `mcp`.
- **Sub-tasks:** the two tasks above are to be created under RAD-388. Their keys set the branch names.
- **Ferleases:** to confirm that the Ferlease previews read QA's StarRocks (assumed in Risks).
- **`user_preference` in the migration:** not in the ticket. Proposal: include it (see portal backend).

### etl

- **StarRocks version:** `RENAME COLUMN` needs 3.3.2+. Check the version of QA and prod before the window.
- **Migration duration:** a rename is metadata-only. Check it on QA (`SHOW ALTER TABLE COLUMN`) before prod.

### portal (backend)

- **Migration number:** `000048` may collide with another open branch. Renumber at merge if needed.

## Approval

| | |
|---|---|
| Reviewer | TBD |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
