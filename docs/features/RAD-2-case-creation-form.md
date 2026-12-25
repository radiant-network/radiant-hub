# RAD-2: Create a case from the case creation form

## Story

- **Link:** [RAD-2](https://ferlab-crsj.atlassian.net/browse/RAD-2) (epic "Case Creation - Qlin prescription").
- **Stories:**

  | Story | Scope |
  |---|---|
  | [RAD-510](https://ferlab-crsj.atlassian.net/browse/RAD-510) | Analysis catalog: case type, primary condition, suggested phenotypes, default priority, diagnostic labs; admin endpoints and page. Builds on the name rename of [RAD-339](https://ferlab-crsj.atlassian.net/browse/RAD-339). |
  | [RAD-511](https://ferlab-crsj.atlassian.net/browse/RAD-511) | MONDO hierarchy (MONDO stays in English) |
  | [RAD-512](https://ferlab-crsj.atlassian.net/browse/RAD-512) | HPO hierarchy. HPO French is [RAD-341](https://ferlab-crsj.atlassian.net/browse/RAD-341) (epic RAD-365). |
  | [RAD-521](https://ferlab-crsj.atlassian.net/browse/RAD-521) | Project renamed study and made optional; `submitter_case_id` unique per tenant; the batch PATCH finds a case by `submitter_case_id` alone |
  | [RAD-522](https://ferlab-crsj.atlassian.net/browse/RAD-522) | `is_sequenced` per case member, set by the server; the case type counts the sequenced members only |
  | [RAD-523](https://ferlab-crsj.atlassian.net/browse/RAD-523) | `submitter_patient_id_type` removed |
  | [RAD-526](https://ferlab-crsj.atlassian.net/browse/RAD-526) | Sex, affected status and vital status of reported relatives (`family_history`). Depends on [RAD-338](https://ferlab-crsj.atlassian.net/browse/RAD-338) (relationship codes). |
  | [RAD-528](https://ferlab-crsj.atlassian.net/browse/RAD-528) | Patient lookup by organization + identifier |
  | [RAD-588](https://ferlab-crsj.atlassian.net/browse/RAD-588) | `person` entity shared by the patient records; silent matching on JHN + date of birth. Implements [RAD-76](https://ferlab-crsj.atlassian.net/browse/RAD-76). |
  | [RAD-533](https://ferlab-crsj.atlassian.net/browse/RAD-533) | `draft` case status removed (portal, ETL, Cypress) |
  | [RAD-577](https://ferlab-crsj.atlassian.net/browse/RAD-577) | `can_create_case` action and default `prescriber` role |
  | [RAD-534](https://ferlab-crsj.atlassian.net/browse/RAD-534) | Case creation endpoint, shared validation, possible prescribers |
  | [RAD-535](https://ferlab-crsj.atlassian.net/browse/RAD-535) | Case drafts (`case_draft`, « Mes brouillons » tab) |
  | [RAD-536](https://ferlab-crsj.atlassian.net/browse/RAD-536) | Case creation page |
  | [RAD-606](https://ferlab-crsj.atlassian.net/browse/RAD-606) | Prenatal case creation form (placeholder, outside this spec) |

- **Assigned reviewer:** TBD
- **Status:** Draft. Product owner meetings held on 2026-12-01 and 2026-12-02; decisions recorded below. The `submitter_case_id` prefix and the catalog content are still open (see open questions).
- **Branch:** one per story, `feat/rad-<story>-<slug>`
- **Acceptance criteria** (proposed, to validate in the stories):
  - **AC1 (create):** a user with the permission submits the form; the case is created in one step with status `submitted`, and the confirmation screen shows its `submitter_case_id`.
  - **AC2 (patient):** a new patient (organization + identifier) is created with the case; an existing one, found by the lookup, is reused as is, never duplicated. A new patient joins the person with the same health insurance number and date of birth, else a new person, and the response never says which (RAD-588).
  - **AC4 (clinical data):** the proband's observed and not-observed phenotypes (with onset for the observed ones), consanguinity, ancestry, primary condition, clinical note and family are stored as the batch path stores them.
  - **AC5 (all or nothing):** an invalid submission returns field errors and writes nothing.
  - **AC6 (access):** a user without the permission gets a 403.
  - **AC7 (pipeline):** a created case later receives its sequencing experiments and tasks through `PATCH /{tenant}/cases/batch`, named by its `submitter_case_id`.
  - **AC8 (catalog):** picking an analysis sets the case type and primary condition, preselects its default priority, offers its diagnostic labs and shows its suggested phenotypes.
  - **AC9 (ontologies):** the HPO and MONDO pickers browse the hierarchy; HPO shows French labels in French, MONDO stays in English.
  - **AC10 (draft):** a form with at least the analysis, the proband's organization and their name can be saved as a draft, then reopened, deleted or turned into a case by its author or its prescriber only.

## Chosen approach

**Summary:** a dedicated synchronous endpoint, `POST /{tenant}/cases`, creates one case with its patients and fetus in one transaction, from the form input. The server derives what the form does not ask, mostly from the analysis catalog. Drafts live apart from cases until they are submitted. The input is the wireframe in `radiant-case-create-wireframe` (Lucas, 2026-09-25), whose `CLAUDE.md` is the behavioural spec of the form.

### opendatalake

- **No change.** `hpo_terms_v1` and `mondo_v1` already carry `parents` (direct `is_a` ids). MONDO has no official French source and stays in English; HPO French is RAD-341.

### etl

- **Terms (RAD-511, RAD-512):** `hpo_term` and `mondo_term` (shared DB) get `parents`. Migration and re-import of the two tables. Done for HPO by [RAD-574](https://ferlab-crsj.atlassian.net/browse/RAD-574), which also loads `alt_ids`. The portal reads these tables, not the `ontology-tree-api` service suggested in the comments on RAD-511 and RAD-512.
- **Study (RAD-521):** the ETL reads `project` and `cases.project_id` directly (`pipeline_case`, the `clinical/*_facts_select.sql`), so it ships with the rename. The four batch builders (SNV, CNV, somatic, QC) send `submitter_case_id` alone, and the `no_project_code` rule (`radiant/tasks/decision.py`) goes, or a case without study never runs.
- **Seeds (RAD-523):** `seeds.sql` drops `submitter_patient_id_type`.
- **Case members (RAD-522):** no change. The pipelines already run a family with the members that have sequencing.

### portal (backend)

- **Endpoint:** `POST /{tenant}/cases`, one case per call. Returns 201 with the case id and its `submitter_case_id`, or 400 with the errors by field path.
- **Execution model:** synchronous. The case and patient validation rules of the batch move to a shared package, used by the worker and the endpoint. A case created by the form is then the same case as one created by batch, and the ETL patches both.
- **Permission:** a new org-scoped action, `can_create_case`, checked at the ordering organization, which is the proband's organization (`RequireActionAt`, with a resolver reading it from the body). A migration seeds the action. A new default role, `prescriber` (`postgres.DefaultRoles`, re-seeded by `refresh-tenants`), groups `can_create_case` and `can_read_pii`, so a prescriber at an organization can look patients up there, read their PHI and create cases, without the batch rights of `can_ingest_data`.
- **Analysis catalog (RAD-510):** `analysis_catalog` gets the case type, the primary condition (MONDO), the suggested observed phenotypes (HPO), a default priority (`routine` when the admin sets none) and its diagnostic labs (one or more organizations of category `diagnostic_laboratory`). The endpoint derives the case type and primary condition from the analysis; the form preselects the priority and offers the labs.
- **Terms (RAD-511, RAD-512):** `GET /{tenant}/hpo/tree` serves, in one response, every term under Phenotypic abnormality (HP:0000118) with its name and its direct parents, as a flat list: 19,254 terms, 0.3 MB gzipped. The client builds the tree and searches it, as the Qlin prescription form does. HPO names follow the request language (`Accept-Language`); MONDO names stay in English. RAD-511 decides whether MONDO follows the same model.
- **Patient lookup (RAD-528):** by organization + identifier, on an organization where the caller holds `can_read_pii`; read through the tenant's StarRocks `patient` view, so Ranger masks apply. The response carries what the confirmation dialog shows; there is no get by id. The health insurance number is PHI and never a lookup key.
- **Person and patients (RAD-588):** the identity (health insurance number, date of birth, names, sex) moves to a new `person` entity; a `patient` is a person's record at an organization (organization + identifier, `person_id`) and keeps the vital status, a snapshot taken when the patient is created. No rule catches every typo in every country, and a duplicate person can be fixed while a wrong merge cannot, so the server matches strictly and silently, for the proband and each relative, in the form and the batch alike:
  1. a patient with this organization + identifier exists: it is reused as is, with its person;
  2. else, a health insurance number is given and a person of the tenant has the same number and date of birth: a new patient is linked to that person, with the typed vital status; the typed names and sex are ignored;
  3. else, a new person and a new patient are created from the typed fields (vital status `alive` by default, which the user can set to `deceased`, as for a fetus).

  The response is the same in every case, so the form never reveals whether a number exists in the tenant. For now, nothing updates a person, which other organizations may share (see Open questions): a patient update (`PUT /patients/batch`) changes the patient's own fields only (vital status, identifier type), and the PATIENT-002 warning names the identity field that differs, never its values. `patient_jhn_key` is dropped, not moved: two persons may share a number (a typo, or a mismatched date of birth), and the admin page lists them as candidate duplicates. No identifier type (RAD-523).
- **Ordering organization:** the proband's organization. **Diagnostic lab:** chosen in the form among the labs of the analysis.
- **Study and identifier (RAD-521):** the study is optional. `submitter_case_id` is set at creation to the case id behind a fixed prefix (prefix to choose), so it never collides with the identifier of a batch case, and shown on the confirmation screen. The lab's LIMS names the case by it to attach the sequencing through the batch PATCH, with `can_ingest_data`.
- **Case members (RAD-522):** the batch never sends `is_sequenced`. Created by batch: true for the postnatal proband and the fetus, false for the mother of a prenatal case and the other relatives. Created by the postnatal form: a relative ticked « Inclure dans l'analyse génétique » becomes a patient of the case with `is_sequenced` true, as the proband, so a trio is a family case from its creation. In both paths, true once a sequencing of theirs reaches the case. The prenatal form sets its own rule (RAD-606): there the mother is the proband, so a patient, but not necessarily sequenced.
- **Family:** a relative in the analysis becomes a `family` row; its relation codes come from `family_relationship` (RAD-338; the batch binding still limits members to six codes, tracked in the RAD-338 PR). A relative reported only is a `family_history` row with relation, sex, affected status, vital status and an optional condition (RAD-526). The form records the proband's phenotypes only; a reported relative's condition is free text in `family_history`.
- **Clinical data:** phenotypes, consanguinity, ancestry and note are written as the observation rows of the batch path, with the same value sets.
- **Prescriber:** chosen among the members holding `can_create_case` and `can_read_pii` at the proband's organization, whatever role gives them, the author by default. The code never reads a role name: the `prescriber` role only saves admins two grants. The case stores the prescriber in `ordering_physician`, as today; it keeps no other trace of who prepared or submitted it.
- **Status:** `submitted` at creation, so the pipelines see it. Cases have no `draft` status any more: a draft is a `case_draft` row (RAD-533).
- **Drafts:** a `case_draft` table holds the form as JSON (`payload`, `schema_version`), `created_by`, `prescriber_user_id`, a `version` for concurrent saves (409), and the columns the drafts list shows: analysis, proband's organization, identifier (MRN, when typed), first and last name. Saving needs the analysis, the proband's organization and their first and last name; nothing else is validated before « Créer le cas », which creates the case and deletes the draft in one transaction. A draft is visible, editable, submittable and deletable only by its author and its prescriber; other members never see it, and a prescriber replaced on the draft loses it. This covers the PHI it holds: the author typed them, and a prescriber must hold `can_read_pii` at the proband's organization. An idle draft is deleted after 90 days, and the drafts tab says so. No case and no patient exist before the submission. The table is not federated to StarRocks.

### portal (frontend)

- **Form page:** a case creation page in the case app, reached from the case list, built from the Storybook components. It follows the wireframe: five sections, the summary rail with the required-field count, FR/EN.
- **Pickers:** HPO and MONDO tree browser on the term endpoints, with a search that filters the loaded tree and opens it on the matches. The tree view renders only the rows on screen (`@tanstack/react-virtual`): the HPO tree has 95,000 rows once fully opened; analyses, priorities, organizations, relations and onsets from the existing value set and organization endpoints; diagnostic labs from the analysis; prescriber among the tenant members.
- **Patient:** organization (those where the user holds `can_read_pii`) + identifier, then the confirmation dialog from the lookup.
- **Pedigree:** the rail draws the family with the existing pedigree diagram (father, mother, children, not-sequenced members).
- **Drafts:** a « Mes brouillons » tab, separate from the case list, showing only the drafts I created or prescribe (analysis, organization, MRN when typed, first and last name), with a notice that idle drafts are deleted after 90 days. A draft opens the form, not a case page. Deleting one asks for confirmation in a modal.
- **Health insurance number:** one neutral label in the form, for every tenant and instance (part of the form page, no story of its own).
- **Catalog admin page (RAD-510):** a new admin section to edit the analysis catalog, shown with `can_manage_analysis_catalog`.
- **Required fields** (from the wireframe's gate, plus the diagnostic lab):
  - analysis, diagnostic lab;
  - proband: identifier, organization, sex, date of birth, first and last name;
  - at least one observed phenotype;
  - each relative included in the analysis: relationship, sex, identifier, organization, date of birth, first and last name (the wireframe left relationship and sex optional, but `family` and `patient` require them). A reported relative needs nothing.

  Priority (from the analysis), prescriber (the author) and vital status (`alive`) always hold a default. The endpoint checks the same list.
- **Submission:** the form sends its input to `POST /{tenant}/cases`, shows the `submitter_case_id` on the confirmation screen, then opens the new case. Server field errors are shown on their fields.

### mcp

- **Study (RAD-521):** `project_code` / `project_name` become `study_code` / `study_name` in `api_fields.py` and `tools/cases.py`. Its CI checks these fields against the portal `main`: the change merges right after the portal one.
- **Case members (RAD-522):** the case tools return `is_sequenced` per member.
- The other endpoints are additive.

## Modules impacted

| Module | Area | Kind of change |
|---|---|---|
| etl | `hpo_term` and `mondo_term` `parents`; study rename, PATCH key and `no_project_code`; the patient's sex read from `person`; seeds | modified |
| portal (backend) | case creation endpoint, shared validation, patient lookup, `person` entity and matching, drafts, analysis catalog, term endpoints, study rename, `is_sequenced`, `family_history` columns, identifier type removal, `can_create_case`, swagger and generated clients | new / modified |
| portal (frontend) | case creation page, drafts list, catalog admin page, HPO and MONDO tree browser, study labels, not-sequenced members, reported relatives on the clinical card, neutral health insurance number label | new / modified |
| portal (cypress) | creation journey, catalog admin, patient lookup, batch specs touched by the study rename and the identifier type | new / modified |
| mcp | study fields, `is_sequenced`, schema checks after the `person` split | modified |

## Tasks

| # | Task | Story | Component | Depends on | Shippable alone? |
|---|---|---|---|---|---|
| 1 | Term hierarchy in StarRocks | RAD-511, RAD-574 | etl | — | yes (new column, no reader yet) |
| 2 | Term endpoints | RAD-511, RAD-512 | portal (backend) | 1 | yes |
| 3 | Analysis catalog | RAD-510 | portal (backend) | RAD-339 | yes |
| 4 | Catalog admin page | RAD-510 | portal (frontend) + cypress | 3, 14 | yes once 3 is deployed |
| 5 | Study optional and renamed | RAD-521 | portal + etl + mcp | — | no: portal, ETL and MCP ship together |
| 6 | `is_sequenced` | RAD-522 | portal + mcp | — | yes |
| 7 | Identifier type removed | RAD-523 | portal (backend) + etl + cypress | — | yes, with `refresh-tenants` after the migration |
| 8 | Reported relatives | RAD-526 | portal + cypress | RAD-338 | yes |
| 9 | Patient lookup | RAD-528 | portal (backend) + cypress | — | yes |
| 17 | `can_create_case` action and `prescriber` role | RAD-577 | portal (backend) | — | yes |
| 10 | Share the case and patient validation | RAD-534 | portal (backend) | — | yes (no behaviour change) |
| 18 | `person` entity and silent matching | RAD-588 | portal (backend) + etl + mcp | 10 | no: the portal (RAD-636) and the ETL (RAD-637) ship together; the MCP only checks (RAD-638) |
| 11 | Case creation endpoint, possible prescribers | RAD-534 | portal (backend) + cypress | 3, 5, 6, 7, 8, 9, 10, 17, 18 | yes (no client yet) |
| 12 | Case drafts | RAD-535 | portal + cypress | 11 | yes |
| 16 | `draft` case status removed | RAD-533 | portal + etl + cypress | data check | yes |
| 14 | Hi-fi design | — | UX | — | yes |
| 15 | Case creation page | RAD-536 | portal (frontend) + cypress | 2, 11, 12, 14 | yes once 2, 11 and 12 are deployed |

## Merge and rollout order

1. **ETL terms (task 1):** run the term migration on the shared DB before deploying the DAGs, then re-import the open data. Task 2 waits for it in each environment.
2. **Study (task 5):** check the existing data first (no `submitter_case_id` twice in a tenant). Then the portal migration, the ETL and the MCP in the same release.
3. **Identifier type (task 7):** run `refresh-tenants` after the migration, or the tenant `patient` views fail.
4. **RAD-338, then task 8.**
5. **Portal backend:** tasks 2, 3, 6, 9, 10, then 18, then 11 and 12. Task 18 and its ETL part ship in one window, with no `refresh-tenants`:
   - pause `radiant-case-scheduler`, then deploy the portal API, worker and toolbox together: the API startup migrates and rebuilds the tenant views, while a `refresh-tenants` run with an older toolbox would rebuild them without `person`;
   - deploy the ETL, re-create `case_member` and `importable_task` (upgrade note RAD-637), then unpause the scheduler;
   - roll no portal image back past the migration;
   - warn the LIMS integrators of the batch changes (Frozen scope, portal backend).
6. **Fill the analysis catalog** of each tenant, labs included. Until then, no analysis derives its type.
7. **Run `refresh-tenants`** to seed the `prescriber` role in each tenant, then grant it to the prescribers at their organizations (QLIN: see RAD-303). Without it nobody sees the form.
8. **Portal frontend:** tasks 4 and 15, after the backend.

No feature flag: the form and the admin page show only to users holding their action.

## Test strategy

### etl

- **AC9:** integration test of the term insert with `parents`; data QA on terms whose parent is missing.
- **AC7:** a case without study is decided `run` and its PATCH carries `submitter_case_id` alone (RAD-521).

### portal (backend)

- **AC1, AC2, AC4, AC8:** handler and integration tests (testcontainers) that create a solo case and a trio with one new and one existing patient, then read the rows back, `is_sequenced` included.
- **AC2 (RAD-588):** the three matching paths (organization + identifier; number + date of birth; neither, including a known number with another date of birth), from the endpoint and from the worker, return the same response shape.
- **AC5:** an invalid payload writes no row (patient included) and returns its field errors.
- **AC6:** route guard tests (tenant route map, org resolution) and a 403 test.
- **AC7:** a worker test applies a PATCH batch, by `submitter_case_id`, to a case created by the endpoint.
- **AC9:** term endpoints in each language, children of a term, ancestors of a hit.
- **AC10:** a draft saved half-filled, read back by another allowed user, refused to a user without the rights, refused on a stale `version`, submitted into a case and deleted.

### portal (frontend)

- **AC1, AC5, AC8, AC9, AC10:** browser tests (MSW) on the page: required fields, suggestions, tree browser, drafts, server errors on their fields.
- **Cypress:** new specs for the creation journey (AC1) and the catalog admin. Each run creates a case: it uses a dedicated organization so it does not change what other specs read.

### QA (manual)

- **AC7:** create a solo case and a trio on QA, attach sequencing to one through the batch PATCH, and check that the pipelines pick it up.

## Risks and coverage

| Risk | How it is covered |
|---|---|
| A wrong patient reused | Lookup by organization + identifier, confirmation dialog (RAD-528, AC2) |
| PHI shown to the wrong person | Lookup and drafts gated by `can_read_pii` at the patient's organization; lookup read through the masked view (RAD-528) |
| Patient existence revealed by a duplicate health insurance number | Silent matching, same response in every case, no unique constraint on the number (RAD-588). Residual: someone who knows a number and a date of birth sees the stored names once the case exists; accepted |
| Two people merged by a typo in the health insurance number | Matching on number + date of birth together; a mismatch creates a duplicate person, fixed later on the admin page (RAD-588) |
| A case the pipelines cannot reach | Study optional in the ETL, PATCH by `submitter_case_id` (RAD-521, AC7) |
| A wrong case type (solo or family) | `is_sequenced` (RAD-522) |

## Frozen scope

### all

- No prenatal case: a separate prenatal form comes later (RAD-606). Its questions (phenotypes of the mother or the fetus, pedigree, « Mère incluse dans l'analyse », fetus fields, what « Inclure dans l'analyse génétique » means when the mother is the proband) wait for it.
- No edit, cancel or delete of a created case from the form.
- No phenotypes for the other patients of the case (relatives in the analysis): they will be entered as structured fields in a case edit screen, later.
- No sequencing, sample or document at creation: they come later through the batch PATCH.
- No catalog English names.
- No change to the panels of an analysis: the analysis–panel relation (many-to-many expected) is out of scope.
- No French names for MONDO.
- No log of PHI reads in v1 (lookup, drafts).
- No email to the prescriber of a draft.
- No change to how the pipelines handle the relationship codes beyond the six of today: the RAD-338 owner follows it up in their own stories.
- No configuration per tenant or instance: the form is the same everywhere.

### portal (backend)

- The batch endpoints and their validation keep their behaviour, except the study rename (RAD-521), the identifier type (RAD-523), the `draft` status (RAD-533) and, for RAD-588, a health insurance number already used, no longer rejected, a patient update that leaves the identity unchanged, and PATIENT-002 messages without the stored values.
- An existing patient is not updated by the form, even when the typed fields differ.
- No lookup by health insurance number.
- No admin page to correct persons and patients, merge duplicate persons or list candidate duplicates, with PHI restrictions and audit: a later story (outside RAD-588).

## Open questions

### portal (backend)

- **`submitter_case_id` prefix:** which prefix (the ETL's `familyId` uses `CA`). It must not match the identifiers that batch clients already send.
- **Identity updates:** for now nothing updates a person, and the form updates no existing patient. How to correct an identity, and who may, without showing an organization what another one stored, is still to agree on.

### story / product

- **Reviewer:** TBD.
- **Catalog content:** possible duplicates (NPC/NEUTP, HLEB/HLH on act 55412), category per analysis (postnatal assumed), suggested phenotypes and labs per analysis to write.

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
| 2026-12-10 | Task 18: the ETL reads `patient.sex_code` (views `case_member` and `importable_task`, the somatic QC queries). It must read the sex from `person`, in the same window as the portal migration. | [RAD-637](https://ferlab-crsj.atlassian.net/browse/RAD-637) | — |
| 2026-12-11 | Task 18: a patient update must not write a person that other organizations may share, and PATIENT-002 must not quote their values. `PUT /patients/batch` ignores the identity fields until the update rule is agreed (Open questions). | — | Céline Pelletier, review of radiant-portal#2149, 2026-12-15 |
