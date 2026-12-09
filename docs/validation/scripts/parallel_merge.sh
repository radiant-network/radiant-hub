#!/usr/bin/env bash
# Merge gVCFs with bcftools, one contig per job, N jobs at a time, then concatenate in reference order.
# Usage: parallel_merge.sh <ref.fa> <out.vcf.gz> <jobs> <a.gvcf.gz> <b.gvcf.gz> ...
set -euo pipefail
ref=$1 out=$2 jobs=$3
shift 3
export REF=$ref GVCFS="$*" PARTS
PARTS=$(mktemp -d "$out.parts.XXXX")

# Only contigs with records in at least one input, in the reference order.
for f in "$@"; do bcftools index -s "$f"; done | cut -f1 | sort -u > "$PARTS/present"
awk -v d="$PARTS" 'NR == FNR {p[$1]; next} ($1 in p) {n++; print n; print $1 "\t1\t" $2 > (d "/" n ".reg")}' "$PARTS/present" "$ref.fai" > "$PARTS/contigs"

# A regions file per contig: -r would misread the ':' in HLA contig names, and silently return nothing.
# --min-ac 1 drops the merged reference blocks, about 99 % of the lines.
xargs -P "$jobs" -n 1 sh -c 'bcftools merge -g "$REF" -m "all*" -R "$PARTS/$1.reg" -Ou $GVCFS | bcftools view --min-ac 1 -Oz -o "$PARTS/$1.vcf.gz"' _ < "$PARTS/contigs"

awk -v d="$PARTS" '{print d "/" $1 ".vcf.gz"}' "$PARTS/contigs" > "$PARTS/list"
bcftools concat --naive -f "$PARTS/list" -Oz -o "$out"
bcftools index -t "$out"
rm -r "$PARTS"
