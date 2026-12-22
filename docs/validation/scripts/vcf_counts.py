"""Counts of one single-sample VCF, shaped like the StarRocks checks: carriers, zygosity, PAR, ploidy."""

import subprocess
import sys
from collections import Counter

# GRCh38 pseudo-autosomal regions.
PAR = {
    "chrX": [(10001, 2781479), (155701383, 156030895)],
    "chrY": [(10001, 2781479), (56887903, 57217415)],
}


def region(chrom, pos):
    if chrom not in PAR:
        return "-"
    return "PAR" if any(a <= pos <= b for a, b in PAR[chrom]) else "hors PAR"


def zygosity(gt):
    alleles = gt.replace("|", "/").split("/")
    if any(a == "." for a in alleles):
        return "partial" if any(a not in (".", "0") for a in alleles) else "nocall"
    calls = [int(a) for a in alleles]
    if not any(calls):
        return "WT"
    if len(calls) == 1:
        return "HAPLOID_ALT"
    return "HOM" if len(set(calls)) == 1 else "HET"


def main(vcf):
    out = subprocess.run(
        ["bcftools", "query", "-f", "%CHROM\t%POS\t%ALT\t%FILTER\t[%GT]\n", vcf],
        capture_output=True, text=True, check=True,
    ).stdout
    records, multi, zyg, by_chrom, sex_chr = 0, 0, Counter(), Counter(), Counter()
    for line in out.splitlines():
        chrom, pos, alt, filt, gt = line.split("\t")
        records += 1
        if "," in alt:
            multi += 1
        z = zygosity(gt)
        zyg[(z, "PASS" if filt == "PASS" else "nonPASS")] += 1
        if z in ("HET", "HOM", "HAPLOID_ALT", "partial"):
            by_chrom[chrom] += 1
            if chrom in PAR:
                sex_chr[(chrom, region(chrom, int(pos)), z)] += 1
    print(f"records\t{records}\nmultiallelic\t{multi}")
    for k, n in sorted(zyg.items()):
        print(f"zygosity\t{k[0]}\t{k[1]}\t{n}")
    print(f"carried_total\t{sum(by_chrom.values())}")
    for c, n in sorted(by_chrom.items()):
        print(f"carried\t{c}\t{n}")
    for k, n in sorted(sex_chr.items()):
        print(f"sexchr\t{k[0]}\t{k[1]}\t{k[2]}\t{n}")


if __name__ == "__main__":
    main(sys.argv[1])
