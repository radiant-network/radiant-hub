"""Where the child carries an alt and a parent is 0/0, how often does the parent's AB break slivar's hom_ref rules?

slivar-functions.js: hq1 needs AB < 0.02 for hom_ref; moi_dominant needs AB < 0.01 for unaffected.
Usage: python3 parent_ab.py trio.vcf.gz chr20
"""

import subprocess
import sys
from collections import Counter


def main(vcf, region):
    out = subprocess.run(
        ["bcftools", "query", "-r", region, "-f", "[%GT\t%AD\t]\n", vcf], capture_output=True, text=True, check=True
    ).stdout
    c = Counter()
    for line in out.splitlines():
        f = line.rstrip("\t").split("\t")
        gts, ads = f[0::2], f[1::2]
        if not any(a not in ("0", ".") for a in gts[0].replace("|", "/").split("/")):
            continue
        for gt, ad in zip(gts[1:], ads[1:]):
            if gt not in ("0/0", "0|0", "0"):
                continue
            v = [int(x) for x in ad.split(",") if x not in (".", "")]
            if not v or sum(v) == 0:
                c["AD absent ou nul"] += 1
                continue
            ab = sum(v[1:]) / sum(v)
            c["AB = 0"] += ab == 0
            c["0 < AB < 0.02"] += 0 < ab < 0.02
            c["AB >= 0.02 (hom_ref rejeté par hq1)"] += ab >= 0.02
    for k, n in c.most_common():
        print(f"{n:>8}  {k}")


if __name__ == "__main__":
    main(*sys.argv[1:])
