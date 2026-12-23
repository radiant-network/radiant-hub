# RAD-548: Load the ClinVar missense variants by MANE Select protein residue

## Story

- **Link:** [RAD-548](https://ferlab-crsj.atlassian.net/browse/RAD-548) (epic [RAD-70](https://ferlab-crsj.atlassian.net/browse/RAD-70), ACMG classification)
- **Assigned reviewer:** to be assigned
- **Status:** Draft
- **Branch (all repos):** `feat/rad-548-clinvar-missense-residue`
- **Acceptance criteria** (from the story, numbered as cited below):
  1. Given hgvs4variation.txt.gz and mane_v1, when the import runs, then a table has one row per ClinVar variation and MANE Select missense change: Ensembl transcript ID (no version, as in snv__consequence), residue position, reference and alternate amino acids (three-letter codes), ClinVar Variation ID.
  2. Given an HGVS p. that is synonymous, a stop gain, on a non-MANE protein or absent (-), when the import runs, then it gives no row.
  3. Given a variation listed several times with the same change, when the import runs, then it gives a single row.
  4. Given a MANE Select protein whose Ensembl transcript version differs from the one in ensembl_transcript, when the import runs, then its ClinVar changes give no row and their count appears in the import log.
  5. Given a new ClinVar snapshot, when the ClinVar import runs, then this table is rebuilt from the matching hgvs4variation file.
  6. Given the import tests, when they run, then they check a sample with a missense on MANE, one on a non-MANE protein, a synonymous variant, a stop gain and a duplicate.

## Chosen approach

**Summary:** OpenDataLake downloads ClinVar's `hgvs4variation.txt.gz` with the ClinVar VCF, in the same versioned folder, and publishes its missense changes on every RefSeq protein as a new contract. The ETL keeps the MANE Select ones, maps them to the Ensembl transcript with `mane_v1` and `ensembl_transcript`, as `gene_reference_transcript` does, and writes one StarRocks table. No VEP run. The P/LP status stays in `clinvar` and `clinvar_rcv_summary`, joined on the Variation ID.

```mermaid
flowchart TB
    subgraph ncbi["NCBI ClinVar FTP (weekly)"]
        vcf["clinvar_YYYYMMDD.vcf.gz"]
        hgvs["hgvs4variation.txt.gz"]
    end
    subgraph odl["opendatalake: clinvar source, one version"]
        raw["raw: clinvar/&lt;version&gt;/<br>VCF + hgvs4variation"]
        cv1["clinvar_v1"]
        cm1["clinvar_missense_v1<br>missense on every NP_ / YP_"]
        mane["mane_v1"]
        ens["ensembl_transcript_v1"]
    end
    subgraph etl["etl: import_open_data"]
        join{"MANE Select protein<br>and same transcript<br>version in Ensembl?"}
        res[("clinvar_missense_residue")]
        drop["no row,<br>count in the log"]
        cvs[("clinvar")]
    end
    vcf -->|"download"| raw
    hgvs -->|"download, same version"| raw
    raw -->|"normalizer"| cv1
    raw -->|"normalizer: missense rule,<br>header check"| cm1
    cm1 --> join
    mane -.->|"refseq_protein_id"| join
    ens -.->|"transcript_id + version"| join
    join -->|"yes"| res
    join -->|"version differs"| drop
    cv1 -->|"INSERT OVERWRITE"| cvs
    res -.->|"variation_id = name"| cvs
    style vcf fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style hgvs fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style raw fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style cv1 fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style cm1 fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
    style mane fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style ens fill:#eef1f5,stroke:#aab3c0,color:#33404f
    style join fill:#fbf1cd,stroke:#ddc46a,color:#33404f
    style res fill:#d4ecd7,stroke:#7cb98a,color:#33404f
    style drop fill:#f8d7da,stroke:#d98a91,color:#33404f
    style cvs fill:#eef1f5,stroke:#aab3c0,color:#33404f
```

### opendatalake

- **Download:** a second file in the existing `clinvar` source, [`tab_delimited/hgvs4variation.txt.gz`](https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/README) (542 MB, md5 published). It lands next to the VCF, under the ClinVar version (`20261215`). No new source and no new version rule (AC 5).
  - NCBI updates the file weekly and does not archive it. The 2026-12-15 file was written before the `clinvar_20261215` VCF, so the daily discovery gets the matching pair. A version downloaded again later gets the current file, not the original one.
- **Contract:** a new contract source `clinvar_missense`, run by the existing `clinvar` Spark command after `clinvar`, as `clingen_dosage` runs its two contracts. Table `clinvar_missense_v1`, schema below.
- **Extraction, not annotation:** the file already holds ClinVar's translation of each variant to each RefSeq protein. The normalizer only filters lines and splits strings. It knows neither MANE nor Ensembl, and it trusts ClinVar's translation. The file has several lines per variation, one per HGVS expression (genomic, coding, protein…). Four columns are read: `VariationID`, `NucleotideExpression`, `ProteinExpression` and `ProteinChange`. Two real lines of the 2026-12-15 file, 13 columns, shortened:

  ```
  VariationID  Type    NucleotideExpression   ProteinExpression        ProteinChange
  18172        coding  NM_000014.6:c.2915G>A  NP_000005.3:p.Cys972Tyr  p.Cys972Tyr   → one row
  714506       coding  NM_000014.6:c.2532G>A  NP_000005.3:p.Ala844=    p.Ala844=     → no row (synonymous)
  ```

- **Filters, in this order:**
  1. **Header:** the `#Symbol` … `OnRefSeqGene` line has exactly the 13 expected columns, else the job fails (story risk "interoperability").
  2. **Protein expression present:** `ProteinExpression` is not `-` (genomic and non-coding lines have none).
  3. **Nucleotide expression present:** `NucleotideExpression` is not `-`. Without it, the protein change is not ClinVar's translation and can name the wrong residue (CFTR variation 7120 is `p.Gly551Asp`; its line with no nucleotide expression says `p.Glu551Asp`).
  4. **RefSeq protein:** the accession before `:` starts with `NP_`, or `YP_` (mitochondrial proteins, e.g. `YP_003024036.1` for MT-ND5).
  5. **One residue replaced by another:** `ProteinChange` is a three-letter amino acid, a position, a three-letter amino acid (`p.Cys972Tyr`). This drops synonymous changes (`p.Ala844=`, `p.(=)`), frameshifts (`p.Arg12fs`) and in-frame indels (`p.Lys5del`, `p.Ala3_Gly4insSer`) (AC 2).
  6. **Standard amino acids:** both are among the 20 standard ones and differ. This drops stop gains (`p.Arg12Ter`), stop losses (`p.Ter500Arg`) and the rare non-standard codes (`Xaa`: 74 lines, `Try`: 1) (AC 2).
  7. **Duplicates:** one row per distinct variation, protein and change. A variation listed again with the same protein change, e.g. under another nucleotide expression, gives one row (AC 3; 294 k repeats on the MANE proteins alone).
  8. **Empty result:** the job fails when no row passes. The previous version stays published.
- **Versions kept:** every `NP_` and `YP_` protein stays, with its version. The ETL selects MANE Select on the exact version; an expression on another version of the MANE protein (e.g. `NP_000005.2` when MANE names `.3`) stays in the contract but never reaches StarRocks, since residue numbering can differ between versions.
- **Docs:** release notes `clinvar_missense/v1.md`, one entry in `contracts.yml`.

`clinvar_missense_v1`: one row per ClinVar variation and missense change on a RefSeq protein (11.5 M rows, 69 k proteins, on the 2026-12-15 file).

Values from the first example line above (`18172`). `ProteinChange` is matched against `^p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})$`.

| Column | Type | Extraction | Value | Description |
|---|---|---|---|---|
| `variation_id` | int | VariationID, as an integer | `18172` | ClinVar Variation ID, the key of `clinvar` (`name`) |
| `refseq_protein_id` | string | ProteinExpression, the part before `:` | `NP_000005.3` | RefSeq protein with its version, as in `mane_v1.refseq_protein_id` |
| `aa_change` | string | ProteinChange, as is | `p.Cys972Tyr` | same format as `snv__consequence.aa_change` |
| `ref_aa` | string | ProteinChange, 1st group | `Cys` | reference amino acid, three-letter code |
| `protein_position` | int | ProteinChange, 2nd group, as an integer | `972` | residue number, 1-based |
| `alt_aa` | string | ProteinChange, 3rd group | `Tyr` | alternate amino acid, three-letter code |

### etl

- **Table:** a new shared open-data table `clinvar_missense_residue`, created by the init DAG (`IF NOT EXISTS`). Schema below. Column comments carry the descriptions.
- **Insert:** `import_open_data` runs one `INSERT OVERWRITE` from the contract. It keeps the rows whose protein is a `MANE Select` protein of `mane_v1`, and takes its Ensembl transcript only when `ensembl_transcript` has the same transcript version. Same rule as `gene_reference_transcript`: a MANE release built on another Ensembl release gives no row instead of a wrong transcript (AC 1, story risk "genomic formats").
- **Version mismatch count:** after the insert, a count query logs the number of ClinVar changes on a MANE Select protein whose transcript version is not in `ensembl_transcript` (AC 4). With MANE 1.4 and Ensembl 114, expected 0.
- **Gate:** the insert is skipped when the contract is held back (no pre-contract table). It is rebuilt when `clinvar_missense`, `mane` or `ensembl_transcript` moves, so a new ClinVar version rebuilds it (AC 5).
- **Release:** the contract enters `ICEBERG_OPEN_DATA_CONTRACT_MAPPING`, so `open_data_release` records it. Not added to the reannotation watch lists: nothing is denormalised into the variant tables.
- **Weekly refresh:** every Saturday, `reannotate_open_data` triggers `import_open_data`, which reads the latest ClinVar version.
- **QA (dbt):** a source for the table. Accepted values on `ref_aa` and `alt_aa` (the 20 standard amino acids). `ref_aa` differs from `alt_aa`. Each `transcript_id` exists in `gene_reference_transcript` with `is_mane_select`.

`clinvar_missense_residue`: primary key (`transcript_id`, `protein_position`, `alt_aa`, `variation_id`), hash on `transcript_id`, 1 bucket (2.58 M rows on 18.6 k transcripts, 2.58 M variations, on the 2026-12-15 file).

| Column | Type | Description |
|---|---|---|
| `transcript_id` | VARCHAR(32) NOT NULL | Ensembl MANE Select transcript, without version, as in `snv__consequence.transcript_id` |
| `protein_position` | INT NOT NULL | residue number on the MANE Select protein, 1-based; PM5 looks up this residue |
| `alt_aa` | VARCHAR(3) NOT NULL | alternate amino acid, three-letter code |
| `variation_id` | INT NOT NULL | ClinVar Variation ID; join `clinvar.name` for the P/LP status and `clinvar_rcv_summary` for the stars |
| `ref_aa` | VARCHAR(3) NOT NULL | reference amino acid, three-letter code |
| `aa_change` | VARCHAR(16) NOT NULL | e.g. `p.Arg123Cys`, the format of `snv__consequence.aa_change`; PS1 joins on it |

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| opendatalake | ClinVar source download list, `clinvar` Spark command, new normalizer with format checks, contract and release notes, test fixture | new / modified |
| etl | open-data DDL and insert, `import_open_data` task list and gate, contract mapping, init DAG, dbt source and tests, `import_open_data` docs, upgrade note | new / modified |

No portal or MCP change: the first reader is the ACMG classifier (RAD-70).

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Publish the ClinVar missense contract | opendatalake | second ClinVar download, normalizer, contract, release notes, unit tests on a sample of the real file | — | yes (no reader) |
| 2 | Load the ClinVar missense residues into StarRocks | etl | DDL, insert, mismatch count, mapping, gate, dbt tests, docs, upgrade note | Task 1 (contract schema) | yes (new table, no reader) |

No UX or Labels task: no user-visible text.

## Merge and rollout order

1. opendatalake: task 1 merged and deployed. The next ClinVar version (weekly) lands both files and publishes `clinvar_missense_v1`. Skipped → the ETL preflight fails on the missing Iceberg table, unless the source is in `RADIANT_OPEN_DATA_USE_LEGACY_TABLES`.
2. etl: task 2. Run the init DAG (creates the table), then `import_open_data` with `force_import`. Skipped init → the insert fails on the missing table.
3. Same order on prod.

No backfill: the table is rebuilt whole at each import. No feature flag.

## Test strategy

| Module | How the story is proven |
|---|---|
| opendatalake | • Normalizer unit test on a sample of the real file: a missense on a MANE protein and one on a non-MANE protein give a row each (AC 1); a synonymous change, a stop gain, a stop loss, a frameshift and `-` give none (AC 2); a change listed twice gives one row (AC 3, AC 6).<br>• A changed header fails the job; a file with no missense fails the job (story risk). |
| etl | • Integration test of the insert on the local stack: a MANE Select protein maps to its Ensembl transcript; a non-MANE protein gives no row (AC 1, 2); a MANE protein whose transcript version differs from `ensembl_transcript` gives no row and is counted (AC 4). |
| QA (manual) | • `open_data_release` lists `clinvar_missense` after the first import, with the ClinVar version (AC 5).<br>• Row count close to 2.58 M; mismatch count 0; dbt tests pass. |

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Genomic formats: a MANE release that does not match the Ensembl release maps a residue to the wrong transcript | The insert matches the MANE transcript on its version in `ensembl_transcript`; the mismatches give no row and are counted in the log. A ClinVar expression on another version of the MANE protein (65.7 k rows on 2026-12-15) gives no row, since its numbering can differ. |
| Interoperability: an NCBI file with no versioned contract | Exact header check and empty-result check fail the ODL job; the last good version stays published and the ETL reads it. |

## Frozen scope

| Module | Not covered |
|---|---|
| all | P/LP status and stars (stay in `clinvar`, `clinvar_rcv_summary`); the PS1/PM5 rules (RAD-70); portal and MCP display. |
| opendatalake | In-frame indels, stop changes and other protein changes: a MINOR of the contract adds them when a story reads them. The GRCh38 genomic and coding expressions of the file. |
| etl | Protein changes outside MANE Select (MANE Plus Clinical included). The `NP_` versions other than the MANE one. |

## Open questions

| Module | Questions |
|---|---|
| etl | • Start codon changes (`p.Met1Val`, 4.5 k MANE rows) match the rule but VEP calls them `start_lost`, not missense. Proposal: keep them; the classifier only looks up missense, so they are never read. |

## Options considered

- **Where the MANE mapping happens:** in the ETL insert (chosen above: `mane_v1` and `ensembl_transcript` are separate ODL sources with their own versions, and the ETL already joins them for `gene_reference_transcript`), or in the ODL normalizer (one source reads two other contracts and picks their branches; smaller contract, 2.6 M rows). Preliminary lean: ETL.
- **Contract scope:** missense on every RefSeq protein (chosen above, 11.5 M rows, reusable for another MANE release), or every protein expression of the file, parsed (17.8 M rows, ready for in-frame indels, no reader yet). Preliminary lean: missense only.

## Approval

| | |
|---|---|
| Reviewer | **to be assigned** |
| Date | … |
| Plan review duration | … min |
| Decision | Approved / Approved with adjustments / Rework needed |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| 2026-12-23 | Filter 3 (nucleotide expression present), found in the OpenDataLake implementation: a line with no `NucleotideExpression` is not ClinVar's translation and can name the wrong residue. Added to the opendatalake filters. | — | Spec updated in this PR; re-approval by the spec reviewer |
| 2026-12-23 | Filter 4 (RefSeq protein) keeps `YP_` too, found in the OpenDataLake implementation: mitochondrial proteins have a `YP_` accession, not `NP_`. Added to the opendatalake filters. | — | Spec updated in this PR; re-approval by the spec reviewer |
