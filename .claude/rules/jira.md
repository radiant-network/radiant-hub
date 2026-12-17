# Jira

- **Target:** site `ferlab-crsj.atlassian.net`, cloudId `eab895fe-1598-42e6-8ca8-eaa6fa501dfe`, project `RAD`. Tickets created before 2026-10-01 live in `SJRA` on `d3b.atlassian.net` and keep that key. Use the claude.ai Atlassian connector; for an operation missing from its tools (versions, for one), `discover` it, then call it through `executeRead`/`executeWrite`/`executeDestructive`.
- **Read a ticket in full:** request the `comment`, `issuelinks` and `subtasks` fields and `expand: changelog`. They hold the reproduction details, the QA defects and the open questions.
- **Detect a QA bounce:** a move to `QA` later reverted to an in-progress status means that QA rejected the work. Read the comments posted after it, the `Defect` subtasks and the linked defects, and summarise the QA findings before you propose anything.
- **Each write needs its own go-ahead:** create, edit, comment, transition, link. Show the full content first (summary, type, components, description, or the comment body) and wait. Silence or an ambiguous answer is not a go-ahead. After the write, give the link of each ticket created or changed (`https://ferlab-crsj.atlassian.net/browse/<KEY>`).
- **Before you create a ticket,** look for one that already covers the need (a RAD ticket, or a spec in `docs/features/`). Complete it rather than open a second one.
- **Each new ticket has at least one component:** `api` (portal backend), `ui` (portal frontend), `cypress` (portal Cypress specs), `etl`, `opendatalake`, `mcp`, `nextflow`, `keycloak`. Propose them from the modules impacted and let the user adjust. If the list looks stale, check `allowedValues` of `components` with `getJiraIssueTypeMetaWithFields`.
- **A new story with the `ui` component gets a `UX Design` sub-task** assigned to Lucas (the UX designer). Include it in the preview of the story.
- Write in English. Write each URL as a Markdown link, `[text](url)`: the connector saves a bare URL as plain text, not a link.
