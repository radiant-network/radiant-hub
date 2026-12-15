# RAD-532: Serve the gene coverage of a sample with its QC status

## Story

- **Link:** [RAD-532](https://ferlab-crsj.atlassian.net/browse/RAD-532)
- **Assigned reviewer:** Karl Ritchie, gaelle
- **Status:** Draft
- **Branch:** `feat/rad-532-gene-coverage-api` (hub, portal)
- **Acceptance criteria** (rewrite of 2026-12-15 from gaelle's comments of 2026-12-03 and 2026-12-11, to paste into the ticket):
  - **AC1:** the list returns one page of genes (at most 200) and the filtered total; each gene has its symbol, Ensembl ID, size, mean depth, % of bases at each depth from 5x to 1000x, and its status.
  - **AC2:** a gene with no symbol is returned under its Ensembl ID.
  - **AC3:** the request gives a depth D and a completeness C; omitted, they take the case type's defaults (germline: 30x, 98%); a value outside the offered lists gets a 400.
  - **AC4:** germline status, in this order: unmappable (mean below 5x, or less than 10% of bases at 5x), pass (% at D ≥ C), warning (% at D ≥ 95%), else fail. These limits are hardcoded.
  - **AC5:** somatic status: same rule with somatic values, all TBD.
  - **AC6:** one set of limits per case type, the same for every tenant.
  - **AC7:** the summary returns the total, the count per status, the size-weighted mean depth and the rule (offered values, defaults, applied D and C, warning floor, unmappable limits).
  - **AC8:** the summary ignores the status filter and applies the others.
  - **AC9:** the gene search keeps genes whose symbol (or Ensembl ID, for a gene with no symbol) starts with the text, case ignored.
  - **AC10:** panel, uploaded list, search and statuses combine: a gene must match all of them.
  - **AC11:** sort on any column; by default, worst status first, then lowest % at D, then symbol.
  - **AC12:** the panels route returns every tenant gene panel with N (its genes in the sample) and M (all its genes), N = 0 included.
  - **AC13:** the match route tells, for each uploaded entry, whether it is a gene of this sample.
  - **AC14:** the export returns a CSV of the selected genes, or of all filtered genes, at the requested D and C, in the requested sort, with no page limit.
  - **AC15:** a pseudoautosomal gene uses its X row only: one row per symbol.
  - **AC16:** a re-aligned sample shows the coverage of its newest alignment only.
  - **AC17:** a sample with no coverage rows gets a 200 with an empty list.
  - **AC18:** a user who is not a member of the tenant or lacks the case search permission gets a 403; an unknown case, or a sample outside the case, gets a 404.

## Chosen approach

**Summary:** five new read routes in the portal API compute each gene's status in StarRocks from `gene_coverage`, the per-tenant table the ETL already fills (RAD-369), with the limits hardcoded in the API and returned to the UI.

### portal (backend)

- **Routes:** `POST /{tenant}/cases/{case_id}/{seq_id}/gene_coverage/list`, `…/summary`, `…/export`, `…/match`, and `GET …/panels`. Case and sample go in the path, as for the occurrence routes and the existing case-and-sample tasks route. No task in the path: the API picks the alignment.
- **Access:** action `can_search_case`, as for the occurrences. Each route checks that the sample belongs to the case (404 otherwise), as the CNV profile route does.
- **Body:** the usual list body (`search_criteria` without SQON, `sort`, `limit`, `page_index`) plus `criteria: { depth, completeness }`. The summary and the panels ignore paging; the export ignores paging and takes the selection as a list of genes.
- **Data:** first reader of `gene_coverage`. Reads run as the caller, as for every tenant route; the tenant's table policy already covers every table of the tenant database, so no Ranger change.
- **Which alignment:** `gene_coverage` holds one set per current alignment of a sample. The API keeps the alignment that matches the sample's histology: a tumoral sample takes `alignment_somatic_variant_calling`, any other sample `alignment_germline_variant_calling`. The normal of a tumor-normal case is aligned as germline, so a rule by case type would find nothing for it. The type comes from the tenant's task, sequencing and sample views; the shared pipeline views stay closed to users.
- **Newest alignment (AC16):** held by the ETL, which replaces a sample's coverage at each re-alignment. The API adds nothing.
- **One row per symbol (AC15):** the X row of a pseudoautosomal gene, else the first chromosome for any other duplicate symbol.
- **Rule:** one hardcoded rule per case type: offered depths (5 to 1000x) and completenesses (100, 98, 95, 90%), defaults, warning floor, unmappable limits, status order. The summary returns it, so the UI holds no limit.
- **Status in StarRocks:** filter, counts and worst-first sort run on ~20,000 genes with server-side paging, so the status is a SQL expression built from the rule, never computed after the read. The depth column is chosen from the validated depth only.
- **Values:** % from 0 to 100. Rounding before the comparison: not decided yet (see open questions).
- **Panels (AC12):** the tenant gene panel materialized view that the variant filters already use, joined on the symbol.
- **Match (AC13):** an entry matches the symbol or the Ensembl ID of a gene of this sample, case ignored. Aliases are out of scope.
- **Export (AC14):** a streamed CSV, on the model of the access log export. Columns: open in RAD-650.
- **Contract:** new endpoints and types only. Swagger, the TypeScript client and the Python client are regenerated; Postman gets the five requests.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| portal (backend) | gene coverage routes, handlers and repository, coverage rule, gene coverage table definition and test fixtures, Swagger, Postman | new |
| portal (frontend) | generated TypeScript client | modified (generated) |
| etl, mcp | none: the table exists unchanged, and new endpoints change no field the MCP copies | — |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Gene coverage list, summary and panels | portal (backend) | rule, alignment choice, status expression, list, summary and panels routes, Swagger, clients, Postman, tests | — | yes (additive) |
| 2 | Gene coverage export and match | portal (backend) | export and match routes, Swagger, clients, Postman, tests | Task 1 | yes (additive) |

Task 1 alone unblocks RAD-646 and RAD-648. No Labels task: the API returns codes, and the UI stories own the labels. No UX task: the screens are in the UI stories.

## Merge and rollout order

1. Task 1: its merge deploys QA. The `gene_coverage` migration of RAD-369 must have run in the environment (not verified on QA): without the table, every route fails.
2. Task 2, then the UI stories (RAD-646, RAD-648, RAD-650) against the deployed API. A Ferlease preview reads the QA API from `main`, so a UI PR needs the backend merged first.
3. Prod: with the portal release that carries both tasks, after the ETL release that carries RAD-369 (v1.3.0 or later).

No feature flag: nothing calls the routes until the UI ships. No backfill: cases imported before RAD-369 have no coverage and get an empty list (AC17) until they are imported again (out of scope).

## Test strategy

### portal (backend)

- **AC1, AC2, AC4, AC11, AC15:** repository tests on fixtures built from one example set: one gene per status, a gene exactly at 95%, a gene at 97.96%, a gene with no symbol, a PAR gene on X and Y.
- **AC3, AC6:** handler tests: defaults, each offered value, a value outside the lists.
- **AC7, AC8, AC9, AC10:** the same filters run through the list and the summary; the summary counts stay put with a status filter.
- **Alignment choice, AC16, AC17:** fixtures with a germline sample, a tumor-only sample, a tumor-normal normal and a sample with no rows.
- **AC12, AC13, AC14:** panel counts with an empty panel; match with a typo, a gene outside the sample, a lower-case symbol and an Ensembl ID; export with and without a selection, in a given sort.
- **AC18:** the route and action guards of the API, plus a sample of another case.

### portal (cypress)

- **AC1, AC7:** proposal: one API spec on the list and the summary of a QA case with coverage, once QA has one. Reported as not run until then.

### QA (manual)

- **AC1, AC4, AC16:** on one QA germline case, compare a few genes with the DRAGEN coverage file of its alignment.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Patient data: coverage belongs to a patient sample | Every route checks the tenant action and the case-sample link, and reads as the caller under Ranger |
| Genomic formats: % stored as floats; a gene exactly at a limit must get the right status | The rounding decision (open questions) and fixtures at 95% and 97.96% |
| Clinical rules: the limits decide which genes a counselor reviews | Limits in one place, returned to the UI, tested on the example set, values from the counselors |

## Frozen scope

### all

- Limits per tenant, and limits an admin can edit.
- Per-exon coverage: no exon data exists.
- HPO, OMIM and Orphanet panels: tenant panels only.
- Gene aliases in the search and the match.
- The tumor of a tumor-normal case: it has no alignment task of the two types, so no coverage rows.
- Backfill of the coverage of cases imported before RAD-369.

### portal (backend)

- No change to the gene panel view, the occurrence routes or the existing gene search.
- The export file name: set by the UI.

## Open questions

### story / product

- **Somatic limits (AC5, blocking for somatic only):** all values unknown. Proposal: move somatic to a follow-up story; until then a somatic case gets the % with no status. See options.
- **Rounding before the status:** a gene at 97.96% shows "98.0". See options.
- **Completeness below the warning floor:** at C = 90%, a gene at 93.4% is pass (pass is checked before the 95% floor). Intended?
- **Place of unmappable in the default sort (AC11):** waiting for the PM in RAD-646. The summary returns the order, so the answer changes a constant only. Proposal: the prototype's order (fail, warning, unmappable, pass).
- **CSV columns (AC14):** open in RAD-650. Proposal: gene, Ensembl ID, size, mean depth, % at the 10 depths, status, D and C used.

### portal (backend)

- **Routes and body:** to confirm with gaelle and Karl (path form above).
- **Readings of gaelle's comments to confirm:** AC8 (the summary ignores the status pills), AC10 (filters combine), N of a panel ignores the other filters.
- **Alignment choice (Jeremy):** does the normal of a tumor-normal case always get a germline alignment? Can one sample get both alignment types? Can any other task type write a coverage file? Is the histology `tumoral`, `normal`, or empty for a germline sample?
- **Cell colours of "show all depths":** see options.
- **`gene_coverage` migration on QA:** confirm it ran.

## Options considered

| Axis | Option | Behaviour | Pro | Con | Effort |
|---|---|---|---|---|---|
| Somatic | A1 | Germline only; somatic case gets % with no status; somatic in a follow-up story (preliminary lean: unblocks the story now) | Starts now | Somatic users wait | S |
| Somatic | A2 | Somatic case gets a 404 until its limits exist | Simplest | The UI must handle a 404 for a valid case | S |
| Somatic | A3 | Keep somatic in this story | One delivery | Blocked until the values exist | M |
| Rounding | B1 | Round to one decimal, then compare (preliminary lean: status matches the value shown) | Status = displayed value | Lenient by up to 0.05 point | S |
| Rounding | B2 | Truncate to one decimal | Never overstates coverage | 97.96 shown as 97.9 | S |
| Cell colours | C1 | The API returns a status per depth up to D (preliminary lean: rule in one place) | One rule, one rounding | Slightly larger response | S |
| Cell colours | C2 | The UI computes them from the summary's rule | Smaller response | Rule and rounding written twice | S |

## Approval

| | |
|---|---|
| Reviewer | Karl Ritchie, gaelle |
| Date | … |
| Plan review duration | … min |
| Decision | … |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
