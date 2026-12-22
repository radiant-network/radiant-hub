"""Count loci (CHROM-POS-REF-ALT) present on more than one line once multiallelics are split, as the pipeline does.

Usage: python3 dup_loci.py merged.vcf.gz
"""

import subprocess
import sys
from collections import Counter


def main(vcf):
    split = subprocess.Popen(["bcftools", "norm", "-m-", "-Ou", vcf], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    query = subprocess.Popen(["bcftools", "query", "-f", "%CHROM-%POS-%REF-%ALT\n", "-"], stdin=split.stdout, stdout=subprocess.PIPE, text=True)
    loci = Counter(line.rstrip("\n") for line in query.stdout)
    dups = {k: n for k, n in loci.items() if n > 1}
    print(f"loci: {len(loci)}, en double: {len(dups)}, ex. {list(dups)[:3]}")


if __name__ == "__main__":
    main(sys.argv[1])
