# RAD-532: Serve the gene coverage of a sample with its QC status

## Story

- **Link:** [RAD-532](https://ferlab-crsj.atlassian.net/browse/RAD-532)
- **Assigned reviewer:** Karl Ritchie
- **Status:** Draft
- **Branch:** `feat/rad-532-gene-coverage-api` (hub, portal)
- **Acceptance criteria** (based on the comments):
  - **AC1:** the list returns one page of genes (at most 200) and the filtered total; each gene has its symbol, Ensembl ID, size, mean depth, % of bases at each depth from 5x to 1000x, and its status.
  - **AC2:** a gene with no symbol is returned under its Ensembl ID.
  - **AC3:** the request gives a depth D and a completeness C; omitted, they take the case type's defaults (germline: 30x, 98%); a value outside the offered lists gets a 400.
  - **AC4:** germline status, in this order: unmappable (mean below 5x, or less than 10% of bases at 5x), pass (% at D ≥ C), warning (% at D ≥ 95%), else fail. These limits are hardcoded.
  - **AC5:** somatic status: same rule, with the germline values until the somatic ones are known.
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

**Summary:** five new read routes in the portal API compute each gene's status in StarRocks from `gene_coverage`, the per-tenant table the ETL already fills (RAD-315, loaded since RAD-369), with the limits hardcoded in the API and returned to the UI.

### portal (backend)

- **Routes:** `POST /{tenant}/cases/{case_id}/{seq_id}/gene_coverage/list`, `…/summary`, `…/export`, `…/match`, and `GET …/panels`. Case and sample go in the path, as for the occurrence routes and the existing case-and-sample tasks route. No task in the path: the API picks the alignment. Decided on 2026-12-15 in the spec review.
- **Access:** action `can_search_case`, as for the occurrences. Each route checks that the sample belongs to the case (404 otherwise), as the CNV profile route does.
- **Body:** the usual list body (`search_criteria` without SQON, `sort`, `limit`, `page_index`) plus `criteria: { depth, completeness }`. The summary ignores paging; the export ignores paging and takes the selection as a list of genes. The panels route takes no body.
- **Data:** first reader of `gene_coverage`. Reads run as the caller, as for every tenant route; the tenant's table policy already covers every table of the tenant database, so no Ranger change.
- **Which alignment:** `gene_coverage` holds one set per current alignment of a sample. The API keeps the alignment that matches the sample's histology: a tumoral sample takes `alignment_somatic_variant_calling`, any other sample `alignment_germline_variant_calling`. The normal of a tumor-normal case is aligned as germline, so a rule by case type would find nothing for it. The type comes from the tenant's task, sequencing and sample views; the shared pipeline views stay closed to users.
- **Newest alignment (AC16):** held by the ETL, which replaces a sample's coverage at each re-alignment (its copy step is keyed on the sample). The API adds nothing.
- **No symbol (AC2, AC9, AC13):** when Ensembl has no name for a gene, the ETL stores the raw DRAGEN name in `symbol`: an `ENSG…` ID, possibly with its version suffix. The API treats a `symbol` that starts with `ENSG` as no symbol and returns `ensembl_gene_id`, which has no version, in its place; the search and the match use that ID. A symbol that Ensembl does not know keeps its name and has no Ensembl ID.
- **One row per symbol (AC15):** the row of the first chromosome in string order, the order the ETL uses for the Ensembl IDs (`11` before `2`, `X` before `Y`). A pseudoautosomal gene thus keeps its X row.
- **Rule:** one hardcoded rule per case type: offered depths (5 to 1000x) and completenesses (100, 98, 95, 90%), defaults, warning floor, unmappable limits, status order. The summary returns it, so the UI holds no limit.
- **Somatic rule (AC5):** its own constants, set to the germline values. Somatic stays in this story. When the counselors give the somatic values (default depth, default completeness, warning floor, unmappable limits), only these constants change: no change to the routes or the UI. Decided on 2026-12-15 in the spec review.
- **Status in StarRocks:** filter, counts and worst-first sort run on ~20,000 genes with server-side paging, so the status is a SQL expression built from the rule, never computed after the read. The depth column is chosen from the validated depth only.
- **Values:** `coverage_*x` hold fractions stored as `FLOAT`. The API multiplies them by 100, then rounds, and returns % from 0 to 100. A `FLOAT` reads a limit value back just under it (0.95 → 94.9999988, 0.90 → 89.9999976), so the comparison must run on the rounded value. Rounding mode: not decided yet (see open questions).
- **Panels (AC12):** the tenant gene panel materialized view that the variant filters already use, joined on the symbol.
- **Match (AC13):** an entry matches the symbol or the Ensembl ID of a gene of this sample, case ignored. Aliases are out of scope.
- **Export (AC14):** a streamed CSV, on the model of the access log export. Unlike that `GET`, it is a `POST` with a body, so the UI fetches the file in code rather than following a link (RAD-650). Columns: open in RAD-650.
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

- **AC1, AC2, AC4, AC11, AC15:** repository tests on fixtures built from one example set: one gene per status, a gene exactly at 95% loaded as `FLOAT` (as the ETL stores it), a gene at 97.96%, a gene named by a versioned `ENSG` ID, a PAR gene on X and Y, a symbol on two autosomes (`11` and `2`).
- **AC3, AC5, AC6:** handler tests: defaults, each offered value, a value outside the lists; a somatic case gets the somatic rule.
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
| Clinical rules: the limits decide which genes a counselor reviews | Values from the counselors, hardcoded in one place and returned to the UI; tests on the example set, with genes exactly at 95% and at 97.96% for the rounding |
| Clinical rules, somatic: the germline limits apply to somatic samples until the counselors give theirs; tumor samples are usually sequenced deeper, so almost every gene will be pass | Known and accepted on 2026-12-15; the counselors are told in the ticket; the somatic constants change alone once the values are known |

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

- **Rounding before the status:** the UI shows one decimal, so a gene at 97.96% shows "98.0". Compared unrounded, it would be warning at C = 98% while it shows 98.0, and a gene stored at exactly 95% would read 94.9999988 and fail. Proposal: round to one decimal, then compare; the API returns the rounded value, so the screen, the CSV and the status agree. The leniency, 0.05 point at most, is one base or less for a gene of up to 2,000 coding bases. See options.
- **Completeness below the warning floor:** at C = 90%, a gene at 93.4% is pass (pass is checked before the 95% floor). Intended?
- **Place of unmappable in the default sort (AC11):** waiting for the PM in RAD-646. The summary returns the order, so the answer changes a constant only. Proposal: the prototype's order (fail, warning, unmappable, pass).
- **CSV columns (AC14):** open in RAD-650. Proposal: gene, Ensembl ID, size, mean depth, % at the 10 depths, status, D and C used.

### portal (backend)

- **Readings of gaelle's comments to confirm:** AC8 (the summary ignores the status pills), AC10 (filters combine), N of a panel ignores the other filters.
- **Alignment choice (Jeremy):** does the normal of a tumor-normal case always get a germline alignment? Can one sample get both alignment types? Can any other task type write a coverage file? Is the histology `tumoral`, `normal`, or empty for a germline sample?
- **Cell colours of "show all depths":** see options.
- **`gene_coverage` migration on QA:** confirm it ran.

## Options considered

| Axis | Option | Behaviour | Pro | Con | Effort |
|---|---|---|---|---|---|
| Rounding | B1 | Round to one decimal, then compare; the API returns the rounded value (proposal: status matches the value shown) | Status, screen and CSV agree; usual reading (97.96 → 98.0); a limit value read back from `FLOAT` returns to the limit (94.9999988 → 95.0) | A gene up to 0.05 point under C is pass; at C = 100%, a gene of over 2,000 coding bases with one base under D shows 100.0 and is pass | S |
| Rounding | B2 | Truncate to one decimal, then compare; the API returns the truncated value | Never overstates coverage | Unusual reading (97.96 → 97.9, 99.99 → 99.9); a gene stored at exactly 95% reads 94.9999988, shows 94.9 and fails (same at 90%) | S |
| Cell colours | C1 | The API returns a status per depth up to D (preliminary lean: rule in one place) | One rule, one rounding | Slightly larger response | S |
| Cell colours | C2 | The UI computes them from the summary's rule | Smaller response | Rule and rounding written twice | S |

## Approval

| | |
|---|---|
| Reviewer | Karl Ritchie |
| Date | … |
| Plan review duration | … min |
| Decision | … |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
