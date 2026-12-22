"""Write one contig of a gzipped FASTA to a plain FASTA.

Usage: python3 extract_contig.py ref.fna.gz chr20 out.fa
"""

import gzip
import sys


def main(src, contig, dst):
    keep, found = False, False
    with gzip.open(src, "rt") as f, open(dst, "w") as out:
        for line in f:
            if line.startswith(">"):
                if keep:
                    break
                keep = line[1:].split()[0] == contig
                found |= keep
            if keep:
                out.write(line)
    assert found, f"{contig} not found"


if __name__ == "__main__":
    main(*sys.argv[1:])
