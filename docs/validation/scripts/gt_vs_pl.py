"""Count DRAGEN biallelic calls whose GT disagrees with the genotype of lowest PL, by GQ bin.

Usage: python3 gt_vs_pl.py dragen.vcf.gz
"""

import subprocess
import sys
from collections import Counter

PL_GT = {0: "0/0", 1: "0/1", 2: "1/1"}


def main(vcf):
    out = subprocess.run(
        ["bcftools", "query", "-i", 'ALT!~","', "-r", ",".join([f"chr{i}" for i in range(1, 23)] + ["chrX", "chrY"]),
         "-f", "[%GT\t%GQ\t%PL]\n", vcf],
        capture_output=True, text=True, check=True,
    ).stdout
    total, mismatch, by_gq = 0, Counter(), Counter()
    for line in out.splitlines():
        gt, gq, pl = line.split("\t")
        pls = pl.split(",")
        if len(pls) != 3 or "." in pls:
            continue
        total += 1
        gt = "/".join(sorted(gt.replace("|", "/").split("/")))
        best = PL_GT[min(range(3), key=lambda i: int(pls[i]))]
        if gt != best:
            mismatch[(gt, best)] += 1
            g = int(gq) if gq not in (".", "") else -1
            by_gq["GQ<5" if g < 5 else "GQ 5-19" if g < 20 else "GQ>=20"] += 1
    print(f"diploid biallelic calls with 3 PL: {total}")
    for (gt, best), n in mismatch.most_common():
        print(f"  GT {gt} but lowest PL says {best}: {n}")
    for k, n in sorted(by_gq.items()):
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main(sys.argv[1])
