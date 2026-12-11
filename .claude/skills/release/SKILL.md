---
name: release
description: Release a Radiant module (etl, portal, mcp) and deploy it to qlin prod - Jira version and fix versions, the module's release, the infra PR, post-deploy checks, ticket transitions, cleanup. Use when the user prepares, runs or finishes a release or a prod deploy.
---

# Release

State the environment (qlin prod) at the start. Every command against prod, every git or GitHub write and every Jira write needs its own go-ahead (`confidentiality`, `git`, `jira` rules). Working files go in `tmp/<module>-release-<version>-<env>/`.

Then follow the module's file: `etl.md`, `portal.md` or `mcp.md`. The scripts are in `scripts/` next to this file: call them by absolute path from a module, which may be a symlink (`..` does not lead back to the hub).

## Common steps

1. **Jira version** `<module> vX.Y.Z` (`etl v1.4.0`) in project RAD: operation `manageJiraProjectVersion`, action `create`.
2. **Fix versions:** from inside the module, `scripts/ticket-keys.sh <last tag>` lists the RAD keys of the commits since the last release. Add their parent stories. Leave out infra and external tickets. Read the `fixVersions` and `parent` of all of them in one `searchJiraIssuesUsingJql` (`key in (...)`), show the list, and after one go-ahead call `editJiraIssue` per ticket with field `Fix versions` = its current versions plus the new one: the edit replaces the list.
3. **The module's release** (its file).
4. **Infra PR** on `infra/qlin-prod`, under ticket RAD-209: bump the version (its file). After the merge, push a signed empty commit on main: prod requires a GPG-signed HEAD and GitHub's squash commit is not signed by the user.
5. **Post-deploy checks** (its file). Statuses and counts only.
6. **Jira:** the version's tickets in `Ready to Deploy` → `Approved` (transition 41), the others keep their status. Then release the version: `manageJiraProjectVersion`, action `release`, without `moveUnfixedIssuesTo` (the tickets still open keep the fix version).
7. **Cleanup:** ask before deleting `tmp/<module>-release-…/`. Nextflow reports hold sample IDs: delete them. Recommend `/clear` if prod data entered the context.
