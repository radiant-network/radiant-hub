"""Count DRAGEN 0/1 shown 1/1 in Radiant, inside and outside the GIAB confident regions.

Usage: python3 het_to_hom_confident.py <isec dir> <giab bed>
"""

import bisect
import sys
from collections import defaultdict

from classify_isec import norm_gt, records


def load_bed(path):
    iv = defaultdict(list)
    with open(path) as f:
        for line in f:
            c, s, e = line.split("\t")[:3]
            iv[c].append((int(s), int(e)))
    return {c: (sorted(v), [s for s, _ in sorted(v)]) for c, v in iv.items()}


def inside(bed, chrom, pos):
    if chrom not in bed:
        return False
    iv, starts = bed[chrom]
    i = bisect.bisect_right(starts, pos - 1) - 1
    return i >= 0 and iv[i][0] < pos <= iv[i][1]


def main(d, bed_path):
    bed = load_bed(bed_path)
    n_in = n_out = 0
    for dr, ra in zip(records(f"{d}/0002.vcf.gz"), records(f"{d}/0003.vcf.gz")):
        if norm_gt(dr[5]) == "0/1" and norm_gt(ra[5]) == "1/1":
            if inside(bed, dr[0], dr[1]):
                n_in += 1
            else:
                n_out += 1
    print(f"0/1 -> 1/1 : {n_in + n_out}, dans les régions de haute confiance : {n_in}, hors : {n_out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
