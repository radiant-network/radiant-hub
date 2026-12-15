# RAD-341: Show HPO phenotype names in French

## Story

- **Link:** [RAD-341](https://ferlab-crsj.atlassian.net/browse/RAD-341), epic [RAD-365](https://ferlab-crsj.atlassian.net/browse/RAD-365)
- **Assigned reviewer:** **[Name]**
- **Status:** In review
- **Branch:** one per task, `feat/rad-xxxx-<slug>` after its Jira sub-task, in `opendatalake`, `etl` and `portal`. This spec lives on `feat/rad-341-hpo-french-names` in the hub.
- **Acceptance criteria** (proposed update of the story, 2026-12-15; the story gets them once this plan is approved):
  - **AC1:** after an HPO import, `hpo_terms_v1` holds a `name_fr` for each term with an official translation of its current English name, empty otherwise, and OpenDataLake logs how many terms are translated, untranslated, or skipped (candidate, stale or conflicting translation).
  - **AC2:** after the ETL import, `hpo_term` holds `name_en` and `name_fr` as published, and `name` is unchanged.
  - **AC3:** in French, the case page, its preview and the variant page Cases tab show each phenotype in French, or in English when it has no translation.
  - **AC4:** in French, the phenotype filter of the variant page Cases tab matches the French names, or the English name of an untranslated term. In both languages it ignores case and accents.
  - **AC5:** in English or without `Accept-Language`, the names shown are unchanged.
  - **AC6:** in each environment, the ETL migration has added `name_en` and `name_fr` before the portal backend deploys.

## Chosen approach

**Summary:** OpenDataLake lands the official French HPO translation next to `hp.obo` and publishes it as `name_fr` in `hpo_terms_v1`. The ETL copies it into `hpo_term` beside a new `name_en`. The portal reads both through the existing label helper.

### opendatalake

- **Source:** `hp-fr.babelon.tsv`, from the `main` branch of [obophenotype/hpo-translations](https://github.com/obophenotype/hpo-translations/tree/main/babelon). It is Orphanet's translation, part of the HPO International Edition ([Gargano et al., 2024](https://doi.org/10.1093/nar/gkad1005)). The repository has no tags: each download takes the file as it is that day.
- **Download:** a second file of the `hpo_terms` source, in the same raw folder as `hp.obo` (`hpo_terms/<version>/`). Orphanet and HGNC already land two files per version. The folder keeps the copy used, so a re-import gives the same result.
- **Normalizer:** the HPO terms normalizer reads the TSV as a second raw input of the same version and left-joins it on the HPO id, as the Orphanet normalizer joins its two files.
  - It keeps the `rdfs:label` rows with the `OFFICIAL` status whose `source_value` equals the current English name. A `CANDIDATE` translation, or one of an older English label, is skipped, and the term falls back to English.
  - It trims the values and removes the identical rows. A term that still has two different French labels is skipped (5 terms today).
  - It logs the count of terms translated, untranslated, and skipped by reason (candidate, stale, conflicting). The counts need the TSV, so they are logged where it is read. On HPO v2026-12-09: about 12,300 of the 19,999 live terms are translated.
- **Contract:** `hpo_terms_v1` gains a nullable `name_fr`, as its last column. Additive MINOR: `lineage` 1.0 → 1.1 and release notes, as `gnomad_joint` did for its 1.1. Iceberg widens the existing table. The branches published before 1.1 read `name_fr` as null.

### etl

- **Columns:** `hpo_term` (shared database) gains `name_en` and `name_fr`, both nullable, before the generated `term` column, which StarRocks wants last. A migration adds them to the existing table, as the one that added `parents` and `alt_ids`.
- **Import:** the HPO terms import fills `name_en` with the English name and `name_fr` from the contract. `name` keeps the same value until every reader uses `name_en`. On a held-back source (pre-contract table), `name_fr` stays empty.
- **Phenopacket:** the case phenotypes read of the SNV post-processing moves to `name_en`.
- **Data QA:** `name_en` is never null, and `name_fr` is not null everywhere.
- **Readers left on `name`:** the MCP and the generated `term` column. A later ticket moves them and drops `name`.

### portal (backend)

- **Label helper:** the HPO names go through the label helper of [RAD-332](https://ferlab-crsj.atlassian.net/browse/RAD-332): `name_fr` in French, `name_en` otherwise or when `name_fr` is empty. The helper does not change.
- **Reads:** the observed and non-observed phenotypes and the HPO-coded exam values of the case entity. The aggregated phenotypes of the variant interpreted and uninterpreted cases.
- **Phenotype filter:** `phenotypes_term` (`contains`) matches the names in the request's language. One SQL expression folds case and accents, applied to both the stored name and the input, so the two sides follow the same rule. No schema change.
- **Response shape:** unchanged. The names stay in their existing fields.
- **DDL copies:** the test and seed schemas of `hpo_term` gain `name_en` and `name_fr`. The fixtures get a few French names, accents included.

### portal (frontend)

- **No code change:** the frontend already sends the app language ([RAD-333](https://ferlab-crsj.atlassian.net/browse/RAD-333)) and shows the names the API returns.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | HPO terms source, HPO terms normalizer, `hpo_terms_v1` contract and release notes | modified |
| etl | `hpo_term` DDL and migration, HPO terms import, case phenotypes read, data QA | new / modified |
| portal (backend) | case entity phenotypes and exams, variant cases phenotypes and filter, `hpo_term` test and seed schemas, fixtures | modified |
| mcp | none: keeps `name` | — |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | French names in the HPO contract | opendatalake | TSV download, normalizer join and filters, `name_fr` in `hpo_terms_v1` (MINOR 1.1), release notes, specs | — | yes (additive column) |
| 2 | `name_en` and `name_fr` in `hpo_term` | etl | DDL, migration, import, phenopacket read, data QA, integration test | Task 1 (the import reads `name_fr`) | yes, migration first |
| 3 | Phenotype names in the user's language | portal (backend) | Reads through the label helper, filter in the request's language with case and accent folding, DDL copies, fixtures, tests | Task 2 (the columns must exist) | yes, after the ETL migration |

No Labels task: the names come from Orphanet's official translation. No UX task: no screen changes.

## Merge and rollout order

1. **opendatalake, task 1:** deploy, then run `opendatalake-download-hpo_terms` by hand with the current HPO version. Discovery skips a version whose folder exists, so without this run the TSV lands only with the next HPO release. The import that follows republishes the version and moves `latest`.
2. **etl, task 2:** run the migration on the shared database of each environment (QA, then prod) right before the DAGs deploy. The new import fails on an unmigrated table, and also before step 1 widens the contract. Then run `radiant-import-open-data` with `force_import: true`: the gate may already have recorded the republished snapshot.
3. **portal backend, task 3:** after step 2 in each environment, Ferlease previews included (they read QA). The backend reads `name_en`, which fails before the migration.
4. **later ticket:** the MCP and `term` move to `name_en`, then `name` is dropped.

No backfill beyond the forced import. No feature flag.

## Test strategy

### opendatalake

- **AC1:** normalizer spec on an inline OBO and TSV: official label kept; candidate, stale and conflicting labels skipped and counted; identical rows merged; untranslated term empty. A load spec widens a 1.0 table to 1.1, as the `gnomad_joint` spec does. An Airflow test checks that the source declares both files.

### etl

- **AC2:** integration test of the HPO terms import, with `name_fr` in the contract fixture: a translated term, an untranslated term, a held-back source.

### portal (backend)

- **AC3, AC5:** integration tests of the case entity and of the variant cases with `fr`, `en` and no header: French name, English fallback, English unchanged.
- **AC4:** filter tests: a French word typed without its accents and in another case matches; in English, the English name matches.

### portal (cypress)

- **AC5:** the existing specs run in English and stay green. No spec runs in French today: the task 3 PR proposes a French check of the case page phenotypes.

### QA (manual)

- **AC1, AC2:** after the forced import, the count of `hpo_term` rows with a `name_fr` is close to the count OpenDataLake logged.
- **AC3, AC4:** in French, a case with phenotypes, its preview, and a variant's Cases tab, where `epilepsie` finds the epilepsy phenotypes.
- **AC6:** `name_en` and `name_fr` exist in each environment before the backend deploys.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Clinical rules or interpretation: phenotype names are clinical terms | Only Orphanet's official translations of the current English label are shown; any other term falls back to English, so a page can mix both languages |
| Interoperability: new columns in a shared table written by the ETL and read by the portal | Additive columns; the ETL migration runs before the portal deploys in each environment; `name` stays for the readers not moved yet |

## Frozen scope

### all

- **MONDO in French:** no French source.
- **Public HPO gene panel** (`hpo_gene_panel`): its facet and the HPO tab of the variant evidence stay in English.
- **Typo-tolerant search** (`ngram_search`): a later ticket.
- **Dropping `name`:** a later ticket, once the MCP and `term` use `name_en`.
- **A TSV change between two HPO releases:** picked up at the next release, or by a manual re-download.

### opendatalake

- No `CANDIDATE` translations, no French synonyms, no French definitions.

### portal (backend)

- **HPO autocomplete** (`GET /{tenant}/hpo/autocomplete`): unchanged, in English and accent-sensitive. No screen calls it, and the MCP sends no language. [RAD-512](https://ferlab-crsj.atlassian.net/browse/RAD-512) builds the first HPO search of the UI and can reuse the French names and the folding.

### mcp

- Keeps the English names. Its schema copy lists `id` and `name` of `hpo_term` only, so the new columns do not break its CI.

## Open questions

### portal (backend)

- **StarRocks version:** the case and accent folding must run on the QA and prod version (tests use 3.4.2, the local stack 4.0.16). Check on QA.

### story / product

- **Acceptance criteria:** the story gets the criteria above once this plan is approved.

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
