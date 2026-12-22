# Scripts de validation clinique

Scripts de la PoC décrite dans [clinical-validation-strategy.md](../clinical-validation-strategy.md). Ils demandent `bcftools`, `python3` et, pour la comparaison à GIAB, `rtg-tools`.

## Fusion des gVCF d'une famille

| Script | Rôle |
|---|---|
| `parallel_merge.sh <ref.fa> <out.vcf.gz> <jobs> <gvcf>...` | `bcftools merge -g -m 'all*'` un chromosome par tâche, `--min-ac 1`, puis `bcftools concat --naive` dans l'ordre de la référence |
| `pipeline_split.sh <in.vcf.gz> <ref.fa> <region> <out.vcf.gz>` | l'étape SPLIT_MULTIALLELICS de snv-post-processing v4.0.0, pour comparer deux sorties dans la même représentation |
| `same_records.sh <vcf>...` | nombre d'enregistrements et md5 des lignes, pour vérifier que deux sorties sont identiques |

## Comparaison à GIAB

Toujours comparer DRAGEN et Radiant après le même `pipeline_split.sh` : un 1/2 séparé en deux lignes ne s'apparie pas à un 1/2 de la vérité.

```bash
rtg vcfeval -b <giab.vcf.gz> --bed-regions <giab.bed> -c <calls.vcf.gz> -t <ref.sdf> -o <dir> \
  --sample <giab_sample>,<sample> --all-records --threads 4
```

Sans `--all-records`, seuls les variants PASS sont évalués.

## Analyses

| Script | Rôle |
|---|---|
| `vqsr_tranches.py <vcfeval dir>` | vrais et faux par tranche VQSR, et l'effet de chaque seuil |
| `classify_isec.py <isec dir>` | catégories des variants propres à DRAGEN ou à Radiant d'un `bcftools isec`, concordance des génotypes |
| `het_to_hom.py <isec dir> <dragen.vcf.gz>` | les 0/1 DRAGEN devenus 1/1 : site multiallélique, AD, chromosome |
| `het_to_hom_confident.py <isec dir> <giab.bed>` | les mêmes, dans et hors des régions de haute confiance |
| `gt_vs_pl.py <dragen.vcf.gz>` | GT DRAGEN différent du génotype de plus petit PL, par GQ |
| `trio_checks.py <trio.vcf.gz>` | génotypes partiels, parents d'un variant absent des deux, ploïdie du père sur chrX |
| `parent_ab.py <trio.vcf.gz> <region>` | AB des parents 0/0 face aux règles hom_ref de slivar |
| `dup_loci.py <merged.vcf.gz>` | loci en double une fois les multialléliques séparés |
| `vcf_counts.py <vcf.gz>` | décomptes d'un VCF mono-échantillon, comme les contrôles StarRocks |
| `radiant_tsv_to_vcf.py <tsv> <dragen.vcf.gz> <sample>` | export des occurrences Radiant vers un VCF |
| `extract_contig.py <ref.fna.gz> <contig> <out.fa>` | un contig d'une référence FASTA |
