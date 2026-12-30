# RAD-716: Read the new Orphanet format into an orphanet_v2 contract

## Story

- **Link:** [RAD-716](https://ferlab-crsj.atlassian.net/browse/RAD-716) (bug under [RAD-394](https://ferlab-crsj.atlassian.net/browse/RAD-394))
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch:** `fix/rad-716-orphanet-v2` in opendatalake and etl
- **Acceptance criteria** (the ticket has none: derived on 2026-12-30 from its description and the decisions of this spec, to copy into the ticket):
  - **AC1:** the scheduled Orphanet version discovery succeeds on the current Orphadata files and names the version after their release (e.g. `1.15_2026-12-13`).
  - **AC2:** the import publishes `orphanet_v2`, one row per gene–disorder association that names a gene (8,577 of the 8,579 of the 2026-12-13 release), with the columns the new format still carries.
  - **AC3:** an Orphanet file that parses to no row, or with an unexpected root element, fails the import, and the last good version stays published.
  - **AC4:** `orphanet_v1` is no longer written: its last good version stays readable.
  - **AC5:** `orphanet_gene_panel` is rebuilt from `orphanet_v2` with the same columns, and its `disorder_id` is the public ORPHAcode, so the Orphanet link of the portal opens the right disorder.
  - **AC6:** the next discovery on Radiant-TST succeeds after the deploy (ticket: "validate the next scheduled version discovery").

## Chosen approach

**Summary:** Orphadata moved product6 and product9 to a new XML format on 2026-12-14. A new MAJOR, `orphanet_v2`, reads it; the ETL switches to it and takes the ORPHAcode as the disorder id.

### opendatalake

- **What changed upstream:** the root element is now `NJDBOR` (`version="1.15 [2026-12-13]"`). Ids carry a `:` prefix (`:400170`). The gene symbol is `Smb`. The external references, the synonyms, the expert link and the association type moved to new elements. The locus is a single band name (`6q21`), without its key. The association status, the age of death and the Genatlas reference are gone; ClinVar and IUPHAR references are new. The 9 inheritance labels that the ETL maps to a code keep their spelling.
- **Version discovery:** the Orphanet source config reads the `version` attribute of `NJDBOR`, and still of `JDBOR`, so an old file keeps working. The version name stays the release text cleaned up (`1.15_2026-12-13`).
- **Contract `orphanet_v2`:** a new MAJOR, following the module's "Bumping a contract MAJOR" steps: a new row in `contracts.yml`, a new normalizer beside the frozen `Orphanet_v1`, a registry entry and its release notes.
  - **Grain:** one row per gene–disorder association (product6) that names a gene, left-joined on `orpha_code` with the onset ages and inheritance of product9, as in v1. An association without a gene (2 in the 2026-12-13 release) is skipped, and the job logs their number. A disorder and a gene can share several rows, one per association type.
  - **Columns:** the v1 columns that still have a source, with the same names and types. Ids are published without the `:` prefix. `gene_locus` stays the band name. `gene_synonym_list` holds the synonym symbols and names, not the previous ones. When a gene has several references of one source, the first is kept, as in v1.
  - **Dropped:** `association_status`, `gene_locus_key`, `average_age_of_death`, `genatlas_gene_id`.
  - **Checks:** the job fails when the root element is not `NJDBOR`, when either product parses to no row, or when an id is not numeric after its prefix. The last good version stays published (Write-Audit-Publish).
- **Retiring v1:** the module's rule keeps an old MAJOR ingesting beside the new one. `Orphanet_v1` would parse the new files to no row and publish an empty version, so its row leaves `contracts.yml` and its registry entry goes. The `orphanet_v1` table and its versions stay, and its release notes say it is frozen.

### etl

- **Mapping:** `iceberg_orphanet_gene_set` points to `orphanet_v2` in the contract mapping. The pre-contract name `orphanet_gene_set` does not change.
- **Insert:** `orphanet_gene_panel` takes `orpha_code` as `disorder_id`. Today it takes the internal disorder id (`21` where the ORPHAcode is `447`), and the portal builds `https://www.orpha.net/en/disease/detail/<disorder_id>` from it. The other columns and the HGNC resolution (HGNC id, then Ensembl id, then symbol) are unchanged.
- **No schema change:** `orphanet_gene_panel` keeps its columns, so the portal and the MCP read it as today. No migration.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | Orphanet source config (version discovery), Orphanet normalizer v2, contract declaration and registry, release notes | new / modified |
| etl | open-data contract mapping, Orphanet gene panel insert, its integration test fixture | modified |
| portal (backend) | none: same table and columns | — |
| portal (frontend) | none: the Orphanet link becomes right with the data | — |
| mcp | none: `disorder_id` is described as the "Orphanet id", which it becomes | — |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Read the new Orphanet format into `orphanet_v2` | opendatalake | version discovery, v2 normalizer and checks, v1 retired, release notes, fixtures cut from the 2026-12-14 files | — | yes: the ETL keeps reading the last `orphanet_v1` |
| 2 | Build the Orphanet gene panel from `orphanet_v2` with the ORPHAcode | etl | contract mapping, `disorder_id` from `orpha_code`, test fixture | Task 1 deployed and a first `orphanet_v2` version published | no: needs `orphanet_v2` in the catalog the ETL reads |

No UX or Labels task: no user-visible text changes.

## Merge and rollout order

1. opendatalake: merge task 1, deploy the DAGs and the Spark JAR on Radiant-TST, the one OpenDataLake deployment: both of its environments write the same database, which QA reads. Then trigger or wait for the Orphanet discovery and import. Check that `orphanet_v2` has a version. Skipped → task 2 fails its refresh on a missing table.
2. etl: merge task 2 once `orphanet_v2` exists in the catalog that QA reads, then run `import_open_data` (the source moved, so the gate rebuilds the panel). Skipped → the panel keeps the 2025-03-03 Orphanet release, the last one published in `orphanet_v1`, and the wrong link ids.
3. etl on prod: same as step 2, once prod reads the same database. Not verified: the prod infrastructure repo is not at hand, so whether prod reads the contracts or the pre-contract tables (`RADIANT_OPEN_DATA_USE_LEGACY_TABLES`) is still to check.

No backfill: the panel is rebuilt whole at each import. No feature flag.

## Test strategy

### opendatalake

- **AC1:** unit tests of the version discovery on the head of the new file and of an old one.
- **AC2:** normalizer spec on fixtures cut from the real product6 and product9 of 2026-12-14: a disorder with several genes, a gene with several references, a disorder with several inheritance modes, every column of one row.
- **AC3:** normalizer spec on an empty disorder list and on the old root element.
- **AC4:** the contract registry and contracts specs, with v1 no longer declared.
- **AC2, AC3:** a local end-to-end run on the full files, with the row counts in the PR.

### etl

- **AC5:** the existing HGNC reference-table integration test, its Orphanet fixture moved to the v2 columns, checks `disorder_id` = ORPHAcode.

### QA (manual)

- **AC6:** after the deploy, the next scheduled Orphanet discovery and import succeed on Radiant-TST.
- **AC5:** on QA, after the ETL import, the Orphanet tab of a variant's evidence card links to the right disorder on orpha.net.

## Risks and coverage

The ticket checks no business risk. The plan touches a reference annotation panel:

| Risk | How it is covered |
|---|---|
| An empty or partial Orphanet version reaches the panel | the v2 job fails on no row or an unexpected format; v1 stops ingesting |
| The Orphanet facet filters on other disorders | the panel keeps its genes and names; only `disorder_id` changes, to the public code |

## Frozen scope

### opendatalake

- Republishing old Orphanet versions in v2: v2 starts at the current release.
- The new ClinVar and IUPHAR references, the gene type and the previous gene symbols and names: not published until a reader needs them.
- Avoiding the full download at discovery: the server ignores the `Range` header, so the discovery reads the whole 36 MB file. A separate ticket will fix it if needed.

### etl

- Other columns of `orphanet_gene_panel`, the inheritance code mapping, the HGNC resolution.

## Open questions

None. Settled on 2026-12-30: the pre-contract table `orphanet_gene_set` carries `orpha_code` (schema checked on QA), so one insert serves both paths.

## Approval

| | |
|---|---|
| Reviewer | **[Name]** |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
