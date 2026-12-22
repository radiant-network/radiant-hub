#!/usr/bin/env bash
# Prints the record count and an md5 of the records (header excluded) of each VCF.
# Usage: same_records.sh <a.vcf.gz> <b.vcf.gz> ...
set -euo pipefail
for f in "$@"; do
  echo "$(bcftools view -H "$f" | tee >(wc -l > /dev/stderr) | md5) $f"
done
