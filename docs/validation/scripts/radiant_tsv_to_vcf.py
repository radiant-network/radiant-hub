"""Radiant occurrence export (TSV, with or without header) -> single-sample VCF, unsorted, on stdout.

Usage: python3 radiant_tsv_to_vcf.py radiant.tsv dragen.vcf.gz SAMPLE > radiant.unsorted.vcf
The contig header comes from the DRAGEN VCF so both files share the same sequence dictionary.
"""

import subprocess
import sys

MAIN = {f"chr{i}" for i in list(range(1, 23)) + ["X", "Y"]}
# Column order of the export query, used when the file has no header row (StarRocks FILES() unload).
COLUMNS = ["chromosome", "start", "reference", "alternate", "zygosity", "calls", "ad_ref", "ad_alt", "dp", "gq", "filter"]


def rows(tsv):
    """Yield (column index, row) for each data row."""
    with open(tsv) as f:
        first = f.readline().rstrip("\n").split("\t")
        has_header = first[0] == "chromosome"
        idx = {c: i for i, c in enumerate(first if has_header else COLUMNS)}
        if not has_header:
            yield idx, first
        for line in f:
            yield idx, line.rstrip("\n").split("\t")


def value(v):
    return None if v in ("NULL", "\\N", "") else v


def genotype(calls, zygosity):
    # calls is printed as [0,1]; -1 is a missing allele
    if calls:
        alleles = [a.strip() for a in calls.strip("[]").split(",") if a.strip()]
        if alleles:
            return "/".join("." if a == "-1" else a for a in alleles)
    return {"HET": "0/1", "HOM": "1/1", "HEM": "1"}.get(zygosity, "./.")


def main(tsv, dragen_vcf, sample):
    header = subprocess.run(["bcftools", "view", "-h", dragen_vcf], capture_output=True, text=True, check=True).stdout
    contigs = [l for l in header.splitlines() if l.startswith("##contig=<ID=") and l[13:].split(",")[0] in MAIN]
    filters = sorted({fid for idx, r in rows(tsv) for fid in (value(r[idx["filter"]]) or ".").split(";")} - {".", "PASS"})
    out = sys.stdout
    out.write("##fileformat=VCFv4.2\n##source=radiant-export\n")
    out.write("\n".join(contigs) + "\n")
    out.write('##FILTER=<ID=PASS,Description="All filters passed">\n')
    for fid in filters:
        out.write(f'##FILTER=<ID={fid},Description="Radiant filter">\n')
    out.write('##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n')
    out.write('##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">\n')
    out.write('##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">\n')
    out.write('##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">\n')
    out.write('##INFO=<ID=ZYG,Number=1,Type=String,Description="Radiant zygosity">\n')
    out.write(f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{sample}\n")
    for idx, r in rows(tsv):
        chrom = "chr" + r[idx["chromosome"]]
        if chrom not in MAIN:
            continue
        zyg = value(r[idx["zygosity"]]) or "."
        ad_ref, ad_alt = value(r[idx["ad_ref"]]), value(r[idx["ad_alt"]])
        ad = f"{ad_ref or 0},{ad_alt or 0}" if ad_ref or ad_alt else "."
        out.write(
            f"{chrom}\t{r[idx['start']]}\t.\t{r[idx['reference']]}\t{r[idx['alternate']]}\t.\t"
            f"{value(r[idx['filter']]) or '.'}\tZYG={zyg}\tGT:AD:DP:GQ\t"
            f"{genotype(value(r[idx['calls']]), zyg)}:{ad}:{value(r[idx['dp']]) or '.'}:{value(r[idx['gq']]) or '.'}\n"
        )


if __name__ == "__main__":
    main(*sys.argv[1:4])
