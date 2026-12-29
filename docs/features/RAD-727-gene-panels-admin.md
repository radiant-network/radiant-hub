# RAD-727: Manage versioned gene panels in the admin

## Story

- **Link:** [RAD-727](https://ferlab-crsj.atlassian.net/browse/RAD-727) (epic, first release) and [RAD-729](https://ferlab-crsj.atlassian.net/browse/RAD-729) (epic, enhancements)
- **Assigned reviewer:** to be assigned. The data model needs the backend lead's review (RAD-730).
- **Status:** Draft. Written during the holidays on the default decisions of RAD-730, before approval.
- **Branch:** `feat/rad-727-gene-panels-admin`, to be split into the PRs of the Tasks table
- **Acceptance criteria** (summarised from the child stories on 2026-12-28; the stories hold the full text):
  - **RAD-731, versions:** each panel with genes gets a v1 holding them. Variant filters, CNV gene overlap and QC gene coverage give the same results as before, and read only the highest version. A published version cannot change.
  - **RAD-732, list:** the admin section needs `can_manage_analysis_catalog`. Search by code, label or exact gene symbol. Sort by panel and creation date. No panel of another tenant.
  - **RAD-733, create:** from a pasted or uploaded gene list. A duplicate code is refused on the code field, unrecognised genes are listed first, a gene is added once.
  - **RAD-734, edit:** label and description change without a new version. The code is read-only.
  - **RAD-735, publish:** gene changes are a draft until confirmed, with a summary, a required note and a warning from 10 genes removed. A concurrent publication is refused.
  - **RAD-736, history:** date, author, note, gene count, genes added and removed per version, and the version since which each gene is present.
  - **RAD-737, delete:** confirmed, refused when an analysis uses the panel, and the message names the analysis.
  - **RAD-738, export:** the same Excel format everywhere, with a combined sheet from two versions.
  - **RAD-739, duplicate:** a prefilled creation form, and a v1 whose note names the source.
  - **RAD-741, bulk upload:** cannot change genes without a version, nor empty or delete a panel missing from the file.
  - **RAD-742, compare:** panels or versions side by side.
  - **RAD-743, HGNC:** genes renamed or withdrawn by HGNC are marked, never changed.
  - **RAD-744, read-only:** a user without the manage permission sees panels, and any write gives 403.
  - **RAD-745, filter:** « My Network » shows the current version and date of each panel.

## Chosen approach

**Summary:** store each gene list as an immutable numbered version in PostgreSQL, keep `panel_has_genes` as a view of the current version so that no reader changes, and add an admin API and section to the portal.

### portal (backend)

- **Storage:** new tables `panel_version` (number, note, date, author) and `panel_version_gene` (`ensembl_id`, `symbol`, `hgnc_id` as saved). `panel` gets a `description`. Code, label and description stay on `panel`, so editing a label never changes a published version.
- **Current version:** the highest number. `panel_has_genes` becomes a view of it. `gene_panel_mv` keeps its definition, so `refresh-tenants` does not rebuild it and « My Network » has no outage.
- **Backfill:** each panel with genes gets a v1 with no author. Its `hgnc_id` is empty, because the migration cannot read StarRocks. A panel without genes has no version until the first publication. Until its next version, such a gene cannot be reported as withdrawn by HGNC.
- **Label:** `name_en` is required, `name_fr` optional. The form shows one label field. It shows both when the panel already has a French name, as at QLIN: with only one field, a French user would keep seeing the old name after an edit.
- **Routes under `/{tenant}/gene_panels`:** a list with the current version of each panel, one panel with its history, the genes of a version, gene matching, creation, metadata edit, publication, deletion and Excel export. Routes use the panel id.
- **Gene matching:** the resolver of the bulk upload: Ensembl name or ID, then current and unambiguous previous HGNC symbols. Aliases are not recognised. A symbol shared by several Ensembl genes keeps them all, as today.
- **Withdrawn genes:** a gene already in the panel that no longer resolves is carried to the next version as it was saved. This holds in the admin only: the bulk upload skips it with a warning, as today.
- **Concurrency:** a publication names the version it was based on. It is refused with 409 when that is no longer the current one.
- **Filter refresh:** every write of genes refreshes `gene_panel_mv`. If the refresh fails after the save, the response says so, and the UI shows a warning instead of inviting a retry.
- **Permissions:** writes need `can_manage_analysis_catalog`. Reads and export accept `can_view_kb` too, the existing knowledge base permission that the default member role holds. No new permission.
- **Bulk upload:** `PUT /{tenant}/gene_panels` publishes a version for each panel whose genes change and leaves the panels missing from the file alone. A panel for which no gene is recognised is left unchanged, with a warning.
- **« My Network »:** `GET /{tenant}/gene_panels` also returns the current version and its date. Additive: the query bar already reads this endpoint.
- **HGNC flags:** computed on read from `hgnc_gene_lookup`, never stored. A gene that HGNC merged into another one is flagged as withdrawn, not renamed.
- **Export:** built by the backend with the Excel library of the transcript report: a sheet of the panels, a combined view from two versions, then one sheet per version. Headers follow the request language. One export holds at most 200 versions and 200,000 genes.

### portal (frontend)

- **Admin section:** « Gene panels », built on the analysis catalog section: table, side sheet with Information, Genes and Versions tabs, publication dialog.
- **Upload dialog:** the « Upload a gene list » dialog takes its matching source and its submit action as parameters. The query builder keeps its own, and RAD-648 can reuse the change.
- **Read-only page:** the same table and sheet without any write action, on its own route, for users who cannot manage panels. The admin section stays reserved to managers.
- **Compare:** a view of the section, computed in the browser from the genes of each version.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| portal (backend) | panel tables, panel API, bulk upload, Excel export, OpenAPI spec and clients | new / modified |
| portal (frontend) | admin section, read-only page, upload dialog, « My Network » facet, translations | new / modified |
| etl | documentation of the gene panel import DAG, which calls the bulk upload | modified |
| mcp | none: `gene_panel_mv` keeps its columns and definition | none |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Version storage | portal (backend) | Migration, view, bulk upload publishing versions (RAD-731, RAD-741) | none | yes |
| 2 | Read API | portal (backend) | List, history, genes of a version, HGNC flags, export, version in the filter list, clients (RAD-732, API side of RAD-736, RAD-738, RAD-743 to RAD-745) | Task 1 | yes, no caller yet |
| 3 | Write API | portal (backend) | Matching, creation, edit, publication, deletion, clients (RAD-733, API side of RAD-734, RAD-735, RAD-737, RAD-739) | Task 2 | yes, no caller yet |
| 4 | Upload dialog | portal (frontend) | Reusable « Upload a gene list » dialog, same behaviour (RAD-733) | none | yes |
| 5 | List and history | portal (frontend) | List, search, history, export (RAD-732, RAD-736, RAD-738) | Tasks 2, 4 | yes |
| 6 | Create, edit, delete | portal (frontend) | Creation, duplication, metadata edit, deletion (RAD-733, RAD-734, RAD-737, RAD-739) | Tasks 3, 5 | yes |
| 7 | Edit genes | portal (frontend) | Gene edit and publication (RAD-735) | Task 6 | yes |
| 8 | Compare | portal (frontend) | Comparison of versions (RAD-742) | Task 7 | yes |
| 9 | Enhancements | portal (frontend) | HGNC flags, read-only page, version in the filter (RAD-743 to RAD-745) | Task 8 | yes |
| 10 | Import texts | etl | The DAG no longer clears the panels missing from the file | Task 1 | with task 1 |

The product owner reviews the English and French labels in tasks 5 to 9.

UX: RAD-743, RAD-744 and RAD-745 are not in the mockup. Their design is a proposal for the UX designer to review.

## Merge and rollout order

1. portal backend: tasks 1 to 3. The migration runs when the API starts. During the rollout, a bulk upload handled by a pod of the previous release fails and can be retried.
2. etl: task 10, with task 1. Until task 6 is merged, a panel can only be removed through the API: a file without it no longer does.
3. portal frontend: tasks 4 to 9.

No rollback past task 1: as after any migration, the previous release does not start on the migrated database. Fix forward. No feature flag and no backfill outside the migration.

RAD-502 drops `panel.name`. The new code neither reads nor writes it for admin panels, so either order works. The migration number may need to change if another one merges first.

## Test strategy

### portal (backend)

- **RAD-731:** a migration test from the previous schema, and integration tests on StarRocks showing that a published version changes the filter and that removed genes leave it.
- **RAD-733 to RAD-737, RAD-741:** repository and API integration tests on real databases: duplicate code, tenant isolation, concurrent publication, deletion refused by an analysis, upload leaving other panels alone.
- **RAD-738:** the workbook is read back and its sheets are compared.
- **RAD-743:** integration tests on the renamed-gene fixtures.
- **RAD-744:** the route-to-permission tests cover every route.

### portal (frontend)

- **RAD-732 to RAD-739, RAD-742 to RAD-745:** browser tests on the section, the dialog and the facet, with a mocked API. Unit tests on the diff and comparison logic.

### QA (manual)

- **RAD-733, RAD-735:** create and edit a panel on the local stack, then check « My Network » on a case.
- **All:** French and English texts.

## Risks and coverage

| Risk | How it is covered |
|---|---|
| Clinical interpretation: a wrong gene list hides a variant | Draft, summary, required note, warning from 10 removals, immutable history |
| Traceability: a deletion also removes the history | Confirmation says so. Archiving is an open question |
| Regression of the variant filters | Readers are unchanged. Integration tests before and after the migration |
| Unrecognised genes | Listed before saving. The API refuses an unknown gene ID instead of dropping it |

## Frozen scope

### all

- Importing the RQDM panels and their past versions (RAD-740), which needs the real file.
- Renaming a code, the history of codes and the search by former code (last three criteria of RAD-734).
- Restoring an old version.

### portal (backend)

- Bulk upload removal. It stays, made safe, because the ETL DAG calls it.
- A log of label and description edits.
- `POST /{tenant}/genes/search` keeps ignoring previous symbols, so the query builder upload does not change.

### portal (frontend)

- Venn diagram and list of intersections, removed from the mockup.

## Open questions

### story / product

- **Deletion:** permanent, as in the mockup, or archived? Proposal: permanent for now, archive before QLIN users get the section if traceability requires it.
- **Read-only access:** is `can_view_kb` the right permission, and is a separate page right? Proposal: yes to both.
- **Existing cases:** a new version applies to every case at once, as an upload does today. To confirm with the product owner.
- **Export language:** proposal: the language of the interface.
- **Labels:** one language or two? Proposal: see Label above.

### portal (backend)

- **Data model:** The backend lead suggested code, label and description on the version. Proposal: on the panel, see Storage above.
- **`panel_type`:** still used to keep gene lists out of the case list panel filter. Proposal: keep it. Admin panels get the type `uploaded`.

## Approval

| | |
|---|---|
| Reviewer | |
| Date | |
| Plan review duration | |
| Decision | |
| Comments | |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
