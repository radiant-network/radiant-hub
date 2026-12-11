#!/usr/bin/env bash
# The SPLIT_MULTIALLELICS step of snv-post-processing v4.0.0, on one region.
# Usage: pipeline_split.sh in.vcf.gz ref.fa region out.vcf.gz
set -euo pipefail
bcftools annotate -x FORMAT/PRI -r "$3" "$1" -Ou \
  | bcftools norm -c w -m -any -f "$2" --old-rec-tag OLD_RECORD -Ou \
  | bcftools view --min-ac 1 -Oz --write-index=tbi -o "$4"
