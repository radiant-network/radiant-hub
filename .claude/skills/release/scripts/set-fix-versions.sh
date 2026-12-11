#!/usr/bin/env bash
# Adds a fix version to each ticket (adds, never replaces: safe to re-run).
# Usage: set-fix-versions.sh "<version>" RAD-1 RAD-2 ...
# Needs JIRA_EMAIL and JIRA_API_TOKEN (https://id.atlassian.com/manage-profile/security/api-tokens) in the shell.
set -euo pipefail
: "${JIRA_EMAIL:?set JIRA_EMAIL}" "${JIRA_API_TOKEN:?set JIRA_API_TOKEN}"
version=${1:?usage: set-fix-versions.sh "<version>" <keys...>}; shift
[ $# -gt 0 ] || { echo "no ticket keys"; exit 1; }
SITE=https://ferlab-crsj.atlassian.net

failed=0
for key in "$@"; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -u "$JIRA_EMAIL:$JIRA_API_TOKEN" \
    -X PUT -H 'Content-Type: application/json' \
    -d "{\"update\":{\"fixVersions\":[{\"add\":{\"name\":\"$version\"}}]}}" \
    "$SITE/rest/api/3/issue/$key?notifyUsers=false")
  [ "$code" = 204 ] || { echo "FAIL $key: HTTP $code"; failed=$((failed+1)); }
done
echo "$version: $# tickets, $failed failures"
[ "$failed" = 0 ]
