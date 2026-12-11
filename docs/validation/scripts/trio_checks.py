"""Checks on a merged trio VCF (child, father, mother in that order).

1. Partially missing genotypes (e.g. 1/.) per sample.
2. Parents' genotypes where the child carries an alt that neither parent carries in its own calls.
3. Ploidy of the father's genotypes on chrX outside the PARs.

Usage: python3 trio_checks.py trio.vcf.gz
"""

import subprocess
import sys
from collections import Counter

MAIN = [f"chr{i}" for i in range(1, 23)] + ["chrX", "chrY"]
PAR_X = [(10001, 2781479), (155701383, 156030895)]


def rows(vcf):
    cmd = ["bcftools", "query", "-r", ",".join(MAIN), "-f", "%CHROM\t%POS[\t%GT\t%DP\t%GQ]\n", vcf]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as p:
        for line in p.stdout:
            f = line.rstrip("\n").split("\t")
            yield f[0], int(f[1]), [(f[i], f[i + 1], f[i + 2]) for i in (2, 5, 8)]


def alleles(gt):
    return gt.replace("|", "/").split("/")


def has_alt(gt):
    return any(a not in ("0", ".") for a in alleles(gt))


def partial(gt):
    a = alleles(gt)
    return "." in a and any(x != "." for x in a)


def num(v):
    return int(v) if v not in (".", "") else None


def main(vcf):
    names = ["enfant NA12878", "père NA12891", "mère NA12892"]
    part, part_ex = [Counter() for _ in names], [Counter() for _ in names]
    parent_gt, parent_quality = Counter(), Counter()
    x_father = Counter()
    for chrom, pos, calls in rows(vcf):
        for i, (gt, _, _) in enumerate(calls):
            if partial(gt):
                part[i]["partiel"] += 1
                part_ex[i][gt] += 1
            elif gt in ("./.", "."):
                part[i]["absent"] += 1
            if has_alt(gt):
                part[i]["porteur"] += 1
        child, father, mother = calls
        if has_alt(child[0]) and not has_alt(father[0]) and not has_alt(mother[0]):
            for p in (father, mother):
                parent_gt[p[0]] += 1
                dp, gq = num(p[1]), num(p[2])
                if p[0] in ("0/0", "0"):
                    parent_quality["0/0, GQ >= 20 et DP >= 10" if (gq or 0) >= 20 and (dp or 0) >= 10 else "0/0, GQ < 20 ou DP < 10"] += 1
        if chrom == "chrX" and not any(a <= pos <= b for a, b in PAR_X) and has_alt(father[0]):
            x_father["haploïde" if len(alleles(father[0])) == 1 else "diploïde " + father[0].replace("|", "/")] += 1

    print("== 1. Génotypes partiels, chr1-22, X, Y")
    for n, c, ex in zip(names, part, part_ex):
        print(f"  {n}: porteur {c['porteur']}, partiel {c['partiel']}, absent {c['absent']}  ex. {ex.most_common(4)}")
    print("== 2. Enfant porteur, aucun parent porteur : génotype de chaque parent")
    for gt, n in parent_gt.most_common(8):
        print(f"  {gt}: {n}")
    for k, n in parent_quality.most_common():
        print(f"  {k}: {n}")
    print("== 3. Père, chrX hors PAR, sites où il porte un allèle alternatif")
    for k, n in x_father.most_common():
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main(sys.argv[1])
