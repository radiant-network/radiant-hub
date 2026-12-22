"""True and false calls per VQSR tranche, from a vcfeval --all-records output folder, then the effect of each threshold.

Usage: python3 vqsr_tranches.py <vcfeval dir>
A tranche label such as VQSRTrancheSNP99.00to99.30 is filtered at TS 99; it would PASS at a threshold >= 99.30.
"""

import re
import subprocess
import sys
from collections import Counter

TRANCHE = re.compile(r"VQSRTranche(SNP|INDEL)([\d.]+)to([\d.+]+)")


def filters(path):
    out = subprocess.run(["bcftools", "query", "-f", "%FILTER\n", path], capture_output=True, text=True, check=True).stdout
    return Counter(out.splitlines())


def main(d):
    tp, fp = filters(f"{d}/tp.vcf.gz"), filters(f"{d}/fp.vcf.gz")
    # RTG's tabix index carries no record count, so `bcftools index -n` reads 0.
    fn = sum(filters(f"{d}/fn.vcf.gz").values())
    assert fn > 0, "no false negatives read"
    print(f"{'FILTER':<40}{'vrais':>10}{'faux':>10}")
    for f in sorted(set(tp) | set(fp), key=lambda f: -(tp[f] + fp[f])):
        print(f"{f:<40}{tp[f]:>10}{fp[f]:>10}")

    def upper(f):
        m = TRANCHE.fullmatch(f)
        return (m.group(1), float(m.group(3).rstrip("+"))) if m else None

    total_true = sum(tp.values()) + fn
    print(f"\n{'seuil SNP/INDEL':<18}{'sensibilité PASS':>18}{'précision PASS':>16}{'vrais perdus':>14}{'faux gardés':>13}")
    for snp_t, indel_t in [(99.0, 99.0), (99.5, 99.5), (99.9, 99.5), (99.9, 99.9), (99.95, 99.95), (100.0, 100.0)]:
        def passes(f):
            if f == "PASS":
                return True
            u = upper(f)
            return u is not None and u[1] <= (snp_t if u[0] == "SNP" else indel_t)
        t = sum(n for f, n in tp.items() if passes(f))
        x = sum(n for f, n in fp.items() if passes(f))
        print(f"{f'{snp_t}/{indel_t}':<18}{t / total_true:>18.4%}{t / (t + x):>16.4%}{total_true - t:>14}{x:>13}")


if __name__ == "__main__":
    main(sys.argv[1])
