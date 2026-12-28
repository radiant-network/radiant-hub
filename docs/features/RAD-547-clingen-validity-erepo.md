# RAD-547: Import the ClinGen gene-disease validity and Evidence Repository classifications

## Story

- **Link:** [RAD-547](https://ferlab-crsj.atlassian.net/browse/RAD-547) (epic [RAD-70](https://ferlab-crsj.atlassian.net/browse/RAD-70); relates to [RAD-584](https://ferlab-crsj.atlassian.net/browse/RAD-584), HGNC reference, and [RAD-585](https://ferlab-crsj.atlassian.net/browse/RAD-585), ClinGen dosage)
- **Assigned reviewer:** Emmanuel Nau
- **Status:** Approved
- **Branches:** `feat/rad-721-clingen-contracts` (opendatalake, task 1), `feat/rad-722-clingen-tables` (etl, task 2)
- **Acceptance criteria** (copied from the story on 2026-12-18):
  - **AC1:** one row per gene-disease curation: symbol, HGNC ID, disease label, MONDO ID, mode of inheritance, classification, expert panel, date.
  - **AC2:** the HGNC ID column is named `hgnc_id`, the key readers join on.
  - **AC3:** one row per VCEP classification: ClinVar Variation ID, HGVS, classification, expert panel, disease, MONDO ID, criteria as published (e.g. `PM3_Very Strong`), PubMed IDs, URL.
  - **AC4:** a newer download replaces the rows without duplicates and removes the rows absent from it.
  - **AC5:** an export row with no Variation ID, neither in the export nor in the Allele Registry, is skipped and counted in the import log.
  - **AC6:** the import tests check both tables on a sample of each file, including a variant with several criteria and a gene with several curations.

## Chosen approach

**Summary:** OpenDataLake downloads the two ClinGen files and publishes them as Iceberg contracts, like ClinGen dosage (RAD-585). The ETL copies them into two StarRocks tables with `import_open_data`, rebuilt whole at each import. The tables stay raw: the ACMG classifier (RAD-70) applies the rules.

```mermaid
flowchart TB
    subgraph clingen["ClinGen (public)"]
        gv["Gene-disease validity CSV"]
        er["Evidence Repository export"]
        car["Allele Registry API"]
    end
    subgraph odl["opendatalake"]
        rgv["raw: gene-validity.csv"]
        rer["raw: erepo.tsv"]
        rcar["raw: allele_registry_clinvar.tsv"]
        ngv["clingen_gene_validity_v1"]
        ner["clingen_variant_classification_v1"]
    end
    subgraph etl["etl: import_open_data"]
        hgnc[("hgnc_gene_lookup")]
        cv[("clinvar")]
        sgv[("clingen_gene_validity")]
        ser[("clingen_variant_classification")]
    end
    gv -->|"download"| rgv
    er -->|"download"| rer
    rer -->|"Allele Registry IDs of rows without Variation ID"| car
    car -->|"CAid, Variation ID"| rcar
    rgv -->|"normalizer"| ngv
    rer -->|"normalizer: Variation ID from export, else registry"| ner
    rcar --> ner
    ngv -->|"INSERT OVERWRITE"| sgv
    hgnc -.->|"hgnc_id"| sgv
    ner -->|"INSERT OVERWRITE"| ser
    cv -.->|"locus_id by Variation ID"| ser
    style gv fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style er fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style car fill:#fbe0cd,stroke:#e0a877,color:#33404f
    style rcar fill:#fbe0cd,stroke:#e0a877,color:#33404f
    style rgv fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style rer fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style ngv fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style ner fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style hgnc fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style cv fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style sgv fill:#d4ecd7,stroke:#7cb98a,color:#33404f
    style ser fill:#d4ecd7,stroke:#7cb98a,color:#33404f
```

### opendatalake

- **Sources:** two new sources, `UpdateMode.AUTO`, each with its own version and Spark command, because the two files change at different times.
  - `clingen_gene_validity`: the [gene-disease validity CSV](https://search.clinicalgenome.org/kb/gene-validity/download) (1.1 MB). The source name `clingen_dosage` already left this name free.
  - `clingen_erepo`: the [Evidence Repository bulk export](https://erepo.clinicalgenome.org/evrepo/api/classifications/all?matchMode=exact&format=tabbed), tab-separated (34 MB, about 3 minutes to download).
- **Versions:**
  - Gene validity: the date on the `FILE CREATED` line of the title block (`FILE CREATED: 2026-12-18` → `2026-12-18`), read with a byte range as ClinGen dosage does. The server answers a range with `206`. The file is generated on each request, so a new version lands every day.
  - Evidence Repository: the discovery date (`2026-12-18`), since the export carries no date or version of its own. No extra request at discovery. A new version, a 34 MB download (about 3 minutes), lands every day even when nothing changed; Radiant reads weekly.
- **Contracts:** `clingen_gene_validity_v1` and `clingen_variant_classification_v1`. Schemas below.
- **Format checks (story risk "interoperability"):** the job fails when the gene-validity header (the row after the first `+++` line) is not the 10 expected columns, or when the export header is not the 20 expected columns. A row with another number of cells fails the job, and so does a file with no row, or an empty or repeated `curation_id` or `Uuid`: an empty version would empty the StarRocks tables, and a repeated key would silently overwrite a row. The last good version stays published.
- **Missing Variation IDs:** 1,567 of 14,312 export rows have `-` as `ClinVar Variation Id` on 2026-12-18. The export misses the link more than the variant: the ClinGen Allele Registry links 1,475 of them to a ClinVar variation.
  - **Download:** a new optional step of the download DAG, declared by the source config, runs after the files land and before `finalize_download`, like `download_history`. It sends one bulk query to the [ClinGen Allele Registry API](http://reg.clinicalgenome.org/doc/) (spec `AlleleRegistry_1.01.xx_api_v1.pdf`, "Bulk query of alleles with HGVS expressions or identifiers") and lands its answer as `allele_registry_clinvar.tsv` (`caid`, `variation_id`) in the same version folder, so each version stays replayable.
    - **Request:** `POST https://reg.genome.network/alleles?file=id&fields=none+@id+externalRecords.ClinVarVariations`. No authentication: the registry accepts GET and POST without an account, only PUT (registration) needs one.
    - **Body:** plain text, one identifier per line: the export's `Allele Registry Id` of each `-` row (e.g. `CA16020846`); every row has one. Under 1 million lines per request, as the registry's [performance guide](https://reg.clinicalgenome.org/redmine/projects/clingen-allele-registry/wiki/ClinGen_Allele_Registry_Performance_and_Guidelines) advises. 1,567 lines on 2026-12-18, answered in under a second.
    - **Response:** a JSON array with one element per line, in the order of the body. An element is `{"@id": "http://reg.genome.network/allele/CA16020846", "externalRecords": {"ClinVarVariations": [{"variationId": 805819, …}]}}`; `externalRecords` is absent when ClinVar has no variation. A line the registry cannot resolve gives an error object (`errorType`, e.g. `NotFound`) and does not affect the others.
    - **Mapping:** `caid` is the identifier sent, which the last segment of `@id` repeats (1,567 of 1,567 on 2026-12-18). `variation_id` is the `variationId` of `ClinVarVariations`, never more than one on 2026-12-18. A line with an error object, a blank node `@id` (`_:CA`, which the registry gives for some ids it cannot resolve) or no ClinVar link gives no row; their count is logged. When no id is linked at all, the step logs a warning and does not fail: those rows are then dropped by the normalizer and counted.
    - **Failure:** if the call fails (network error, HTTP status other than 200, or an array whose length differs from the number of lines sent), the task fails, so the download job fails. The version is not published, the previous one stays, and the ETL keeps reading it.
  - **Normalizer:** a `-` row takes the Variation ID the registry gives for its Allele Registry Id. A row with neither (92 on 2026-12-18) is dropped and its count is logged (AC 5).
- **Docs:** one release-notes file per contract, one entry each in `contracts.yml` and in the sources table of the README.

`clingen_gene_validity_v1`: one row per gene-disease curation (3,755 on 2026-12-18, 3,097 genes, 59 expert panels).

| Column | Type | From the CSV | Description |
|---|---|---|---|
| `curation_id` | string | ONLINE REPORT, last path segment | ClinGen assertion id, e.g. `CGGV:assertion_92de…-2024-03-14T160000.000Z`; unique |
| `symbol` | string | GENE SYMBOL | symbol as ClinGen writes it |
| `hgnc_id` | string | GENE ID (HGNC) | e.g. `HGNC:20`; always filled |
| `disease_label` | string | DISEASE LABEL | MONDO label |
| `mondo_id` | string | DISEASE ID (MONDO) | e.g. `MONDO:0013212`; always filled |
| `moi` | string | MOI | code as published: `AD`, `AR`, `XL`, `SD`, `MT`, `UD` |
| `sop` | string | SOP | curation SOP version, e.g. `SOP10` |
| `classification` | string | CLASSIFICATION | `Definitive`, `Strong`, `Moderate`, `Limited`, `Disputed`, `Refuted`, `No Known Disease Relationship` |
| `classification_date` | date | CLASSIFICATION DATE | date part of the timestamp (two formats in the file) |
| `expert_panel` | string | GCEP | gene curation expert panel |
| `report_url` | string | ONLINE REPORT | link to the curation page |

`clingen_variant_classification_v1`: one row per VCEP classification with a ClinVar Variation ID, from the export or the registry (14,220 on 2026-12-18). A variant can have several, one per disease or per reclassification (11 variants on 2026-12-18, 10 of them RYR1 with two VCEPs): an ACMG classification is per variant and disease ([Richards 2015](https://doi.org/10.1038/gim.2015.30)), so the table keeps them all.

| Column | Type | From the TSV | Description |
|---|---|---|---|
| `uuid` | string | Uuid | Evidence Repository classification id; unique |
| `variation_id` | int | ClinVar Variation Id, else `allele_registry_clinvar.tsv` | key to ClinVar (`clinvar.name`) |
| `caid` | string, nullable | Allele Registry Id | ClinGen allele id, e.g. `CA114360`; `-` on 131 rows, stored as null |
| `variation_name` | string, nullable | #Variation | preferred HGVS name, e.g. `NM_000277.2(PAH):c.1A>G (p.Met1Val)`; empty on 534 rows, stored as null |
| `hgvs` | array of string | HGVS Expressions | every expression, split on `, ` (up to 219) |
| `symbol` | string | HGNC Gene Symbol | |
| `disease` | string | Disease | |
| `mondo_id` | string | Mondo Id | |
| `moi` | string, nullable | Mode of Inheritance | as published, e.g. `Autosomal recessive inheritance`; empty on 17 rows, stored as null |
| `classification` | string | Assertion | `Pathogenic`, `Likely Pathogenic`, `Uncertain Significance`, `Likely Benign`, `Benign` |
| `criteria` | array of string | Applied Evidence Codes (Met) | codes as published, e.g. `["PS3", "PP4_Moderate", "PM3_Very Strong"]`; empty array when none (296 rows) |
| `pmids` | array of long | PubMed Articles | distinct, in order of first appearance; empty array when none (12,589 rows) |
| `expert_panel` | string | Expert Panel | VCEP name |
| `approval_date`, `published_date` | date | Approval Date, Published Date | |
| `retracted` | boolean | Retracted | 6 rows are `true`; kept so the classifier decides |
| `url` | string | Evidence Repo Link | |

### etl

- **Tables:** two new shared open-data tables, created by the init DAG (`IF NOT EXISTS`). Schemas below.
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` per table from its contract, as for `clingen_dosage_region`. A newer download replaces the whole table: a curation absent from it is removed (AC 4).
- **HGNC id:** the gene-validity insert left-joins `hgnc_gene_lookup` on `id_type = 'hgnc'`, so `hgnc_id` is the current HGNC gene, a merged id included. Without a match, `hgnc_id` is null and the row is kept. Same rule as `clingen_dosage_gene`.
- **Locus:** the variant insert left-joins the StarRocks `clinvar` table on `name = CAST(variation_id AS STRING)` (`name` is a `varchar`) and takes its `locus_id`, the key of the variant tables. `clinvar` has no key on `name`, so the insert takes the lowest `locus_id` of a Variation ID: a Variation ID on several loci keeps the same row at every import. A Variation ID absent from the ClinVar release in use keeps its row with a null `locus_id`. Checked on prod on 2026-12-18: 12,685 of the 12,734 export IDs and 1,465 of 1,471 registry IDs match, each on a single `clinvar` row with a `locus_id`.
- **Order and gate:** each insert is skipped when its contract is held back (no pre-contract table). The gene-validity insert runs after `insert_hgnc_gene_lookup` and is rebuilt when its contract or one of the HGNC sources moves. The variant insert runs after `insert_clinvar` and is rebuilt when its contract or ClinVar moves, and on every run while ClinVar is held back: a held-back source never counts as unchanged.
- **Release:** both contracts enter `ICEBERG_OPEN_DATA_CONTRACT_MAPPING`, so `open_data_release` records them. Both sources join the list of contract sources with no pre-contract Radiant table in the ETL `CLAUDE.md`. Not added to the reannotation watch lists: nothing is denormalised into the variant tables.
- **Weekly refresh:** every Saturday, `reannotate_open_data` triggers `import_open_data`, which reads the latest versions.
- **QA (dbt):** sources for both tables. Accepted values on `classification` and `moi` (gene validity) and `classification` (variants), so a new ClinGen value fails a test. `hgnc_id` format test. Each criterion matches `^[PB][A-Z]+[0-9](_(Supporting|Moderate|Strong|Very Strong|Stand Alone))?$`.

`clingen_gene_validity`: primary key `curation_id`, 1 bucket (~3.8 k rows).

| Column | Type | Description |
|---|---|---|
| `curation_id` | VARCHAR(128) NOT NULL | ClinGen assertion id |
| `symbol` | VARCHAR(64) NOT NULL | symbol as ClinGen writes it |
| `hgnc_id` | VARCHAR(32) NULL | current HGNC id from `hgnc_gene_lookup`, the key readers join on (AC 2); null when ClinGen's id does not resolve |
| `disease_label` | VARCHAR(255) NOT NULL | |
| `mondo_id` | VARCHAR(32) NOT NULL | |
| `moi` | VARCHAR(8) NOT NULL | `AD`, `AR`, `XL`, `SD`, `MT`, `UD` |
| `sop` | VARCHAR(16) NULL | null when ClinGen leaves it empty |
| `classification` | VARCHAR(64) NOT NULL | 7 values, see the contract |
| `classification_date` | DATE NOT NULL | |
| `expert_panel` | VARCHAR(255) NOT NULL | |
| `report_url` | VARCHAR(255) NOT NULL | |

`clingen_variant_classification`: primary key `uuid`, 1 bucket (~14 k rows).

| Column | Type | Description |
|---|---|---|
| `uuid` | VARCHAR(36) NOT NULL | classification id |
| `locus_id` | BIGINT NULL | from `clinvar` by Variation ID, the key readers join the variants on; null when ClinVar does not have the variation |
| `variation_id` | INT NOT NULL | ClinVar Variation ID |
| `caid` | VARCHAR(16) NULL | ClinGen allele id |
| `variation_name` | VARCHAR(65533) NULL | a long insertion can exceed 255 characters |
| `hgvs` | ARRAY<VARCHAR(65533)> NOT NULL | same |
| `symbol` | VARCHAR(64) NOT NULL | |
| `disease` | VARCHAR(255) NOT NULL | |
| `mondo_id` | VARCHAR(32) NOT NULL | |
| `moi` | VARCHAR(128) NULL | |
| `classification` | VARCHAR(32) NOT NULL | |
| `criteria` | ARRAY<VARCHAR(32)> NOT NULL | codes as published (AC 3) |
| `pmids` | ARRAY<BIGINT> NOT NULL | |
| `expert_panel` | VARCHAR(128) NOT NULL | |
| `approval_date`, `published_date` | DATE NOT NULL | |
| `retracted` | BOOLEAN NOT NULL | |
| `url` | VARCHAR(255) NOT NULL | |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | two source configs and version discovery, optional post-download step of the download DAG (Allele Registry query), two Spark normalizers, contracts and release notes, test fixtures | new |
| etl | open-data DDL and inserts, `import_open_data` task list and gates, contract mapping, init DAG, dbt sources and tests, `import_open_data` / `reannotate_open_data` docs, upgrade note | new / modified |

No portal or MCP change: the first reader is the ACMG classifier (RAD-70).

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the ClinGen gene-validity and variant-classification contracts | opendatalake | two sources, versions, Allele Registry step, normalizers with format checks, two contracts, release notes, unit tests on sample fixtures | — | yes (no reader) |
| 2 | Load the ClinGen tables into StarRocks | etl | DDL, two inserts, mapping, gates, dbt tests, docs, upgrade note | Task 1 (contract schemas), RAD-584 (`hgnc_gene_lookup`) | yes (new tables, no reader) |

No UX or Labels task: no user-visible text.

## Merge and rollout order

1. opendatalake: task 1 merged and deployed. The daily discovery lands the first versions. Skipped → the ETL preflight fails on the missing Iceberg tables, unless `RADIANT_OPEN_DATA_USE_LEGACY_TABLES` is `*` (the default) or lists `clingen_gene_validity` and `clingen_variant_classification`.
2. etl: task 2, after RAD-584 is deployed. Right after the deploy and with no import running, run the init DAG (creates the two tables), then `import_open_data` with `force_import` off and `skip_legacy_tables` on, as the RAD-585 and RAD-549 notes do: the import then leaves the held-back sources alone. Steps in the etl `upgrade-notes/RAD-722.yaml`. Skipped init → the Saturday `reannotate_open_data` preflight fails and no open-data source is refreshed.
3. Same order on prod.

No backfill: the tables are rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit tests on a sample of each real file: one row per curation, a gene with several curations (AC 1, 6); one row per classification, a variant with several criteria kept as published, e.g. `PM3_Very Strong` and `BP4_Stand Alone` (AC 3, 6).<br>• Allele Registry step on a mocked answer: the `-` rows' Allele Registry IDs are sent, the answer lands as `allele_registry_clinvar.tsv`; an HTTP error or an answer of the wrong length fails the download job.<br>• A `-` row takes the registry's Variation ID; a row with neither is dropped and counted (AC 5).<br>• A changed header fails the job (story risk).<br>• Version parsing test on the `FILE CREATED` line. |
| etl | • Integration test of the two inserts on the local stack: the HGNC join sets the current `hgnc_id` on a known gene and leaves it null on an unknown id (AC 2); the ClinVar join sets `locus_id` on a known Variation ID and leaves it null on an unknown one; a second import with one curation removed leaves no duplicate and drops the absent row (AC 4). |
| QA (manual) | • `open_data_release` lists both sources after the first import.<br>• Row counts close to the ODL counts; dbt tests pass on QA data.<br>• Count of classifications without `locus_id` (about 55 on prod on 2026-12-18). |

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Genomic formats: strengths spelled the Evidence Repository way (`PM3_Very Strong`, stand-alone strengths such as `BS2_Stand Alone`) | Codes stored as published, one string each. The dbt pattern test fails on a new spelling, so the classifier mapping is updated in one place. |
| Interoperability: two files with no versioned contract, title block above the CSV header | Exact header check in each normalizer fails the ODL job; the last good version stays published and the ETL reads it. A row with another cell count fails too. A failed Allele Registry query fails the download the same way. |

## Frozen scope

| Module | Not covered |
|---|---|
| all | ClinGen dosage (RAD-585); CSpec registry; deriving `no_disease` or mapping criteria to points (RAD-70); portal and MCP display. |
| opendatalake | • The 92 rows with no Variation ID from either source: their `locus_id` could come from the GRCh38 HGVS (SNVs directly, indels with the FASTA).<br>• "Applied Evidence Codes (Not Met)", "Summary of interpretation" and "Guideline" columns of the export. Added in a MINOR when a story reads them. |
| etl | Picking one classification per variant when it has several: the classifier decides (RAD-70). HGNC id for the variant table: readers go through ClinVar or `symbol`. |

## Open questions

None.

## Approval

| | |
|---|---|
| Reviewer | Emmanuel Nau |
| Date | 2026-12-18 |
| Plan review duration | … min |
| Decision | Approved with adjustments |
| Comments | Review comments on PR #80, applied before its merge (batched suggestions, nullable `variation_name` and `moi`, cast of the ClinVar join). |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| 2026-12-23 | The Allele Registry answers some ids it cannot resolve with a blank node `@id` (`_:CA`) instead of an `errorType` (3 ids on 2026-12-23), which failed the whole download. Counted as unresolved. | — | Found by the local test of radiant-open-datalake#59; to be confirmed by Emmanuel Nau |
| 2026-12-23 | An empty ClinGen file would publish an empty version, which the ETL would load over the previous one, and a repeated `curation_id` or `Uuid` would be silently overwritten by the primary key. The ODL job fails on both. | — | radiant-open-datalake#59; to be confirmed by Emmanuel Nau |
| 2026-12-28 | `clinvar` has no key on `name`: a Variation ID on several loci would let the `uuid` key keep a `locus_id` at random. The insert takes the lowest one. Same result as the plain join on prod data of 2026-12-18. | — | Review of radiant-portal-pipeline#433, 2026-12-28 |
| 2026-12-28 | An HGVS over 255 characters (long insertion) would fail the insert at the end of the `import_open_data` chain, and with it every later task. `variation_name` and the `hgvs` elements widened to `VARCHAR(65533)`. | — | Review of radiant-portal-pipeline#433, 2026-12-28 |
| 2026-12-28 | The contract carries an empty `sop` as `""`, not null. Stored as null in StarRocks. | — | Review of radiant-portal-pipeline#433, 2026-12-28 |
| 2026-12-28 | Rollout: `skip_legacy_tables` on, as the RAD-585 and RAD-549 notes, instead of off. Off, the one-time import would reload every held-back source too. | — | to be confirmed by Emmanuel Nau |
