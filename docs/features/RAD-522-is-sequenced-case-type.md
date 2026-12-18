# RAD-522: Flag which case members are sequenced and compute the case type from them

## Story

- **Link:** [RAD-522](https://ferlab-crsj.atlassian.net/browse/RAD-522)
- **Assigned reviewer:** TBD
- **Status:** Draft
- **Branch (all repos):** `feat/rad-522-is-sequenced-case-type`
- **Acceptance criteria** (copied from the story on 2026-12-18):
  - **AC1:** the migration sets `is_sequenced` (not null) on each `family` row: by the creation rule, then true for every member (patient or fetus) with at least one sequencing experiment in the case.
  - **AC2:** creation rule, for a member without sequencing: postnatal proband true, prenatal proband (the mother) false, prenatal fetus true, every other relative false.
  - **AC3:** a case batch (POST, PUT or PATCH) that attaches a sequencing experiment of a member's sample sets that member true, and the case type is computed again.
  - **AC4:** an `is_sequenced` sent by a client is ignored: the batch has no such field.
  - **AC5:** a germline case with exactly one sequenced member is `germline` (solo) in the case list, the case filter and the case page, whatever its number of members.
  - **AC6:** a germline case with two or more sequenced members is `germline_family`.
  - **AC7:** on the case page, the API returns `is_sequenced: false` for a member not sequenced, and the members table and the pedigree show them as not sequenced.
  - **AC8:** a somatic case stays `somatic`.
  - **AC9:** the MCP case tools return `is_sequenced` for each member, and its CI passes against the portal `main`.

## Chosen approach

**Summary:** a stored `is_sequenced` flag on each `family` row, set by one recompute step after every case batch, and the solo/family case type counted on sequenced members instead of all members.

### portal (backend)

- **Storage:** a new column `family.is_sequenced`, not null. The migration backfills it with the creation rule OR "has a sequencing attached to the case". The backfill uses the existing member-to-sample rule: a fetal sample maps to the fetus row, never to the mother.
- **Meaning:** "included in the analysis". It is true at creation for the person analysed (postnatal proband, prenatal fetus), so a case always has at least one sequenced member and its type is known from creation.
- **Recompute step:** one step per case, after the persistence of POST, PUT and PATCH, in the same transaction. It sets the flag of every `family` row of the case from the rule above. One place for the rule. It covers the PUT, which deletes and recreates the `family` rows, and it is idempotent.
- **Which sequencings count:** every sequencing attached to the case, whatever its status. A `revoked` sequencing still counts (known limit, see Frozen scope).
- **Client input:** the batch payloads have no `is_sequenced` field. A value sent by a client is ignored (AC4).
- **Same rule for every case type:** somatic cases get the flag too (their proband is always true). The somatic type never changes (AC8).
- **Non-member sequencing:** a sequencing whose sample matches no `family` row of the case is still attached, no flag changes, and the batch report gets a warning ("matches no member of the case"). The existing `CASE-009` check of the POST is unchanged.
- **Case type:** the case page, the case list and the case type filter count sequenced members: 1 is `germline`, 2 or more `germline_family`. The stored `case_type_code` (`germline` | `somatic`) does not change.
- **API:** each member of the case entity gets `is_sequenced` (boolean, read-only). Its swagger description gives the meaning above. The TS and Python clients are regenerated.
- **Readers:** the `family` table reaches StarRocks through the per-tenant views, recreated at API startup: the new column needs no view change. The ETL reads explicit `family` columns, and its PATCH sends tasks only: no ETL change.

### portal (frontend)

- **Badge:** a "Not sequenced" badge next to the member's role, in the Clinical card and in the member's tab of the Patient information card. The exact display waits for Lucas (open questions).
- **Patient information card:** today it shows member tabs only for `germline_family`, otherwise the proband only. A prenatal case that becomes solo would show the mother and hide the fetus. The behaviour for a solo case with several members waits for Lucas.
- **Labels:** "not sequenced" exists only as the pedigree's accessibility label. The badge gets its own EN/FR key.

### mcp

- **No code:** the tools pass the members through as raw JSON, so `is_sequenced` arrives without a change.
- **Docs:** `search_cases` describes a solo germline case as "one member": it becomes "one sequenced member". `get_case_context` lists whether each member is sequenced.
- **Case agent prompt:** add `is_sequenced` to the members, and "a member with `is_sequenced: false` has no variants: never conclude absence or de novo from them".

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| portal (backend) | PostgreSQL migration, case batch worker (POST, PUT, PATCH), case type computation (entity, list, filter), case entity API, swagger, generated clients | new / modified |
| portal (frontend) | case page Clinical card, Patient information card, translations | modified |
| portal (cypress) | test data of the `cypress` tenant, case type and case page specs | new / modified |
| mcp | tool docs, case agent prompt | modified |
| etl | none (see the separate bug RAD-693) | — |

## Tasks

| # | Task | Component | Content | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Store and maintain `is_sequenced` | portal (backend) | Migration with backfill, recompute step in POST, PUT, PATCH, warning for a non-member sequencing, client value ignored | — | yes (no reader yet) |
| 2 | Case type from sequenced members, API field | portal (backend) | Case type rule in the case page, list and filter; `is_sequenced` in the case entity; swagger and clients | Task 1 | yes |
| 3 | Labels | portal (frontend) | EN/FR key for the badge, text from Lucas | — | yes |
| 4 | Show not-sequenced members | portal (frontend) | Badge in the Clinical and Patient information cards; Patient information card of a solo case with several members | Tasks 2, 3, Lucas's answers | yes once 2 is deployed |
| 5 | Cypress | portal (cypress) | Data in the `cypress` tenant: a case with a not-sequenced relative; specs for the solo type and the badge | Tasks 2, 4 | yes |
| 6 | MCP docs and prompt | mcp | Tool docs and case agent prompt | Task 2 merged | yes |

No UX task: the UX questions are in a comment of the story, to Lucas and Jean-Philippe Thibert.

## Merge and rollout order

1. **Impact count on QA** (done, 2026-12-17): 86 of 545 germline cases move from family to solo, all in qlin (47 postnatal, 39 of 42 prenatal). None has 0 sequenced members.
2. **portal backend:** tasks 1 then 2. The migration runs at deployment. The type changes for the cases above as soon as task 2 is deployed.
3. **Cypress nightly on QA** after the backend merge: the `cypress` tenant has no case that flips, so the existing specs must stay green.
4. **portal frontend:** tasks 3 and 4, after the backend is deployed (the badge reads the new field).
5. **Cypress:** task 5, with the new data.
6. **mcp:** task 6, after task 2 is merged on the portal `main` (its CI tests against it).
7. **Prod count before the release:** run the same impact count on the prod portal database, counts only, command confirmed before it runs. A case with 0 sequenced members reopens the question to Céline. Many family-to-solo cases outside qlin call for a message to that tenant.
8. **Release notes:** one line: "the solo/family type now counts sequenced members only; members not sequenced are shown as such".

No feature flag. The backfill is part of the migration.

## Test strategy

### portal (backend)

- **AC1:** migration test on fixtures covering a postnatal trio with and without the parents' sequencings, a prenatal case with a fetus, twins, and a mother with her own sample.
- **AC2, AC3, AC4:** worker integration tests on POST, PUT (rows recreated) and PATCH (sequencing added later), with a client-sent `is_sequenced`.
- **AC5, AC6, AC8:** repository tests on the case type in the entity, the list and the filter, for solo, family, a family turned solo, and somatic.
- **AC7 (API):** the case entity returns `is_sequenced` for each member.

### portal (frontend)

- **AC7 (display):** unit tests of the badge and of the Patient information card for a solo case with several members.

### portal (cypress)

- **AC5, AC7:** a new spec on the `cypress` tenant: a case with a not-sequenced relative shows as solo in the list and the filter, and shows the badge on the case page. `CaseType.cy.ts` keeps its family case.

### mcp

- **AC9:** the existing CI against the portal `main`, and one manual check that `get_case_context` returns `is_sequenced`.

### QA (manual)

- **AC5:** on QA, a qlin prenatal case counted as family-to-solo now shows as solo, with the fetus still visible.

## Risks and coverage

| Risk (from the story) | How it is covered |
|---|---|
| Clinical rules or interpretation: the solo/family type changes for the cases with a member not sequenced (86 on QA) | Impact count on QA (done) and prod (before the release), release-notes line, optional message to qlin. Frontend task 4 keeps the fetus visible on a prenatal case turned solo. The MCP prompt (task 6) forbids reading a non-sequenced member as "no variant". |

## Frozen scope

### all

- The case creation forms: RAD-534 (postnatal) and RAD-606 (prenatal).
- The ETL: its fetus mapping is the bug RAD-693. RAD-522 does not depend on it.
- Resetting the flag to false: no API path removes a sequencing from a case.

### portal (backend)

- A `revoked` sequencing still marks its member as sequenced. Ignoring it needs a recompute on sequencing status changes (separate ticket).
- Refusing a non-member sequencing in PUT and PATCH, and checking `fetus_id` in `CASE-009`: separate ticket (API contract change).
- A maternal sample for contamination control counts like any attached sequencing (question to Céline).

### portal (frontend)

- The pedigree in the case page, unless Lucas puts it in this story.

## Open questions

### story / product

- **Case with 0 sequenced members** (asked to Céline): only a prenatal case without a fetus can produce it. Options:
  - display it as solo (one `<= 1` condition, no cost);
  - treat it as impossible, as the QA count shows.
  - Also asked: should a prenatal batch without a fetus be refused? If yes, separate ticket.
- **Maternal contamination sample** (to ask Céline): is it ever attached to the case as a sequencing? If yes, separate ticket to count analysis sequencings only.

### portal (frontend)

- **Not-sequenced display** (asked to Lucas and JP): badge in the Clinical and Patient information cards, a greyed row in the sequencing table, or the pedigree.
- **Pedigree:** in this story or another one?
- **Patient information card of a solo case with several members:** which member, and keep the tabs?

## Approval

| | |
|---|---|
| Reviewer | TBD |
| Date | … |
| Plan review duration | … min |
| Decision | … |
| Comments | … |

## Deviation log

| Date | Need found | Option A: new ticket (link) | Option B: re-approval (by whom, when) |
|---|---|---|---|
| … | … | … | … |
