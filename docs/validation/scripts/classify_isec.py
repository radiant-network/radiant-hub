"""Classify a bcftools isec of DRAGEN (file 0) vs Radiant (file 1) into categories, and count genotype concordance.

Usage: python3 classify_isec.py <isec dir>
"""

import subprocess
import sys
from collections import Counter

FMT = "%CHROM\t%POS\t%REF\t%ALT\t%FILTER\t[%GT]\t[%AD]\n"


def records(path):
    out = subprocess.run(["bcftools", "query", "-f", FMT, path], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        chrom, pos, ref, alt, filt, gt, ad = line.split("\t")
        yield chrom, int(pos), ref, alt, filt, gt, ad


def ad_alt(ad):
    parts = ad.split(",")
    return int(parts[1]) if len(parts) > 1 and parts[1] not in (".", "") else None


def kind(ref, alt):
    return "SNV" if len(ref) == 1 and len(alt) == 1 else "indel"


def norm_gt(gt):
    alleles = sorted(gt.replace("|", "/").split("/"))
    return "1/1" if alleles == ["1"] else "/".join(alleles)


def classify(rec, other_positions, filter_label):
    chrom, pos, ref, alt, filt, gt, ad = rec
    if (chrom, pos) in other_positions:
        return "même position, allèles écrits autrement"
    a = ad_alt(ad)
    if a is not None and 1 <= a <= 2:
        return "AD_alt de 1 ou 2"
    if a is None or a == 0:
        return "AD_alt nul ou absent"
    if filt != "PASS":
        return f"non-PASS {filter_label}"
    return f"autre, {kind(ref, alt)}"


def main(d):
    dragen_only = list(records(f"{d}/0000.vcf.gz"))
    radiant_only = list(records(f"{d}/0001.vcf.gz"))
    dragen_pos = {(r[0], r[1]) for r in dragen_only}
    radiant_pos = {(r[0], r[1]) for r in radiant_only}

    print("== Seulement dans DRAGEN (AD et FILTER de DRAGEN)")
    for k, n in Counter(classify(r, radiant_pos, "DRAGEN") for r in dragen_only).most_common():
        print(f"{n:>9}  {k}")
    print("== Seulement dans Radiant (AD et FILTER de Radiant)")
    for k, n in Counter(classify(r, dragen_pos, "VQSR") for r in radiant_only).most_common():
        print(f"{n:>9}  {k}")

    print("== Variants communs : génotype DRAGEN -> Radiant")
    pairs = Counter()
    for dr, ra in zip(records(f"{d}/0002.vcf.gz"), records(f"{d}/0003.vcf.gz")):
        assert (dr[0], dr[1], dr[2], dr[3]) == (ra[0], ra[1], ra[2], ra[3]), "0002 and 0003 out of step"
        pairs[(norm_gt(dr[5]), norm_gt(ra[5]))] += 1
    same = sum(n for (a, b), n in pairs.items() if a == b)
    print(f"{same:>9}  même génotype ({same / sum(pairs.values()):.4%})")
    for (a, b), n in pairs.most_common():
        if a != b:
            print(f"{n:>9}  {a} -> {b}")


if __name__ == "__main__":
    main(sys.argv[1])
