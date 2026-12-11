#!/usr/bin/env bash
# Prints the RAD keys named in the commits between two refs, one per line. Run it from inside the module.
# Usage: ticket-keys.sh <from-tag> [<to-ref>, default origin/main]
set -euo pipefail
from=${1:?usage: ticket-keys.sh <from-tag> [<to-ref>]}
to=${2:-origin/main}
git log --format='%s%n%b' "$from..$to" | { grep -oE 'RAD-[0-9]+' || true; } | sort -t- -k2,2n -u
