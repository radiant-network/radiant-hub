"""Where do DRAGEN 0/1 calls become 1/1 in Radiant? By chromosome, multiallelic origin and Radiant AD.

Usage: python3 het_to_hom.py <isec dir> <original DRAGEN vcf>
"""

import subprocess
import sys
from collections import Counter

from classify_isec import ad_alt, norm_gt, records


def main(d, dragen_vcf):
    hits = []
    for dr, ra in zip(records(f"{d}/0002.vcf.gz"), records(f"{d}/0003.vcf.gz")):
        if norm_gt(dr[5]) == "0/1" and norm_gt(ra[5]) == "1/1":
            hits.append((dr, ra))
    out = subprocess.run(
        ["bcftools", "query", "-i", 'ALT~","', "-f", "%CHROM\t%POS\n", dragen_vcf], capture_output=True, text=True, check=True
    ).stdout
    multi = {(c, int(p)) for c, p in (l.split("\t") for l in out.splitlines())}
    print(f"0/1 -> 1/1: {len(hits)}")
    print(f"  site multiallélique dans DRAGEN : {sum((dr[0], dr[1]) in multi for dr, _ in hits)}")
    ref_zero = sum(1 for _, ra in hits if ra[6].split(",")[0] in ("0", "."))
    print(f"  AD_ref Radiant nul ou absent    : {ref_zero}")
    for c, n in Counter(dr[0] for dr, _ in hits).most_common(5):
        print(f"  {c}: {n}")
    for dr, ra in hits[:5]:
        print(f"  ex. {dr[0]}:{dr[1]} {dr[2]}>{dr[3]}  DRAGEN {dr[5]} AD={dr[6]}  Radiant {ra[5]} AD={ra[6]}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
