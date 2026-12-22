# Stratégie de validation clinique de Radiant

Pour l'équipe Radiant, les bioinformaticiens et les cliniciens qui valident l'interprétation des variants germinaux et somatiques. Prérequis : [vue d'ensemble de l'architecture](../architecture/overview.md).

**En une phrase :** on montre d'abord que Radiant restitue fidèlement les variants des fichiers d'entrée et que la recherche les trouve (phase 1), puis que des cliniciens y trouvent les mêmes variants pathogènes que dans QLIN (phase 2).

La phase 2 n'a de sens qu'une fois la phase 1 passée : sans elle, un variant manqué ne dit pas si l'outil ou l'analyste est en cause.

## Chaîne validée

```mermaid
flowchart LR
  G["gVCF DRAGEN<br/>par membre"] --> P["snv-post-processing<br/>génotypage conjoint,<br/>normalisation, VEP, Exomiser"]
  P --> V["VCF post-traité"]
  V --> E["ETL<br/>Iceberg puis StarRocks"]
  E --> A["API portail"]
  A --> U["UI / cliniciens"]
  style G fill:#eef1f5,stroke:#aab3c0,color:#33404f
  style P fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
  style V fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
  style E fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
  style A fill:#cfe3f5,stroke:#6fa8d6,color:#33404f
  style U fill:#d4ecd7,stroke:#7cb98a,color:#33404f
```

Les gVCF de chaque membre entrent dans `snv-post-processing` par le samplesheet de l'ETL (colonne `gvcf`, `etl/radiant/tasks/nextflow/inputs.py:29`). L'ETL charge ensuite le VCF que ce pipeline produit.

## Phase 1 : fidélité des données et de la recherche

Environnement : **QA**. Les échantillons sont publics et consentis : on peut lire leurs variants ligne à ligne, ce qu'on ne pourra pas faire en production.

### Jeu de données

Quinze échantillons 1000 Genomes en WGS, appelés avec DRAGEN 4.4.7, déjà dans les entrées Nextflow de QA :

| Famille | Échantillons | Référence externe |
|---|---|---|
| 1KGP-1463, trio CEPH | NA12878 (enfant), NA12891, NA12892 | NA12878 = HG001 : benchmark GIAB et régions de haute confiance ; Platinum Genomes pour le pedigree |
| 1KGP-SH032, trio CHS | HG00514 (enfant), HG00512, HG00513 | appels 1000 Genomes haute couverture |
| 1KGP-Y117, trio YRI | NA19240 (enfant), NA19238, NA19239 | appels 1000 Genomes haute couverture |
| six singletons | HG00096, HG00171, HG00409, HG00742, HG01593, HG01985 | appels 1000 Genomes haute couverture |

Pour chaque échantillon, DRAGEN fournit le gVCF que lit `snv-post-processing`, mais aussi son VCF individuel (`hard-filtered.vcf.gz`), avant le génotypage conjoint, ainsi que les VCF CNV et SV et le CRAM. Les rôles de l'enfant et des parents sont à confirmer dans les fichiers `.ped`.

Seul NA12878 a une vérité GIAB : l'arbitrage par la vérité se fait sur lui. Les autres échantillons passent le test principal sans arbitre, et les trios couvrent les champs de trio (origine parentale, mode de transmission, de novo).

Échantillons GIAB à ajouter, depuis les données ouvertes DRAGEN :

| Priorité | Échantillons | Apport |
|---|---|---|
| 1 | trio ashkénaze HG002 (enfant), HG003, HG004 | vérité GIAB pour les trois membres, donc pour la transmission et les de novo ; benchmark des gènes médicalement difficiles (CMRG) et des SV sur HG002, utile pour les CNV |
| 2 | trio chinois HG005 (enfant), HG006, HG007 | vérité GIAB, autre ascendance |
| 3 | HCC1395 et HCC1395BL (hors GIAB) | paire tumeur-normal de référence avec vérité SEQC2, pour le somatique |

Condition : la même version de DRAGEN qu'en production, et le gVCF fourni. Sinon la mesure contre la vérité porte sur une autre version de l'appelant.

Les citations de code renvoient à radiant-portal-pipeline `main` à `74b330c` (2026-12-04) et radiant-portal `main` à `e92a364` (2026-12-03).

### Test principal : Radiant contre le VCF DRAGEN

Pour chaque échantillon, ce que montre Radiant contre le VCF individuel que DRAGEN a produit pour lui. Ce test couvre toute notre chaîne d'un coup : post-traitement, ETL et portail.

- **Côté Radiant :** l'ensemble des occurrences de l'échantillon, lu dans StarRocks par SQL, avec les jointures de l'API (occurrence jointe à `snv_variant`) et sous l'identité d'un utilisateur, par la passerelle MySQL du portail. L'API liste au plus 200 occurrences par page (`portal/backend/internal/utils/repositories.go:14`) : la parcourir pour 4 à 5 millions de variants par génome est trop lent. C3 vérifie ensuite que l'API montre le même ensemble.
- **Comparaison par ensembles, pas par lignes :** chaque côté est réduit à `(chrom, pos, ref, alt) → génotype` pour l'échantillon. `bcftools isec` sépare les variants communs, propres à DRAGEN et propres à Radiant ; les champs (génotype, AD, DP, GQ) sont comparés sur les communs.
- **Normalisation :** les deux côtés passent par `bcftools norm` (alignement à gauche, multialléliques séparés), ou la comparaison passe par `rtg vcfeval`. Sinon, un même variant écrit autrement compte comme une différence.
- **Résultat :** un bilan par catégorie (communs, génotype différent, absents de Radiant par filtre, absents de DRAGEN, inexpliqués). Seuls les inexpliqués se lisent à la main.
- **Chaque différence tombe dans une catégorie :**
  - un filtre attendu de l'ETL (tableau de la section C2) ;
  - un génotype changé par le génotypage conjoint, par exemple un appel faible ajouté chez un parent parce que son gVCF le supporte ;
  - un écart inexpliqué, à localiser avec C1 à C3.
- **Arbitrage par la vérité,** sur les échantillons GIAB et dans les régions de haute confiance :
  - pour chaque différence : Radiant a perdu un vrai variant, ajouté un faux, ou corrigé DRAGEN ;
  - en global : sensibilité et précision du VCF DRAGEN, puis de l'export Radiant, contre la vérité, par type (SNV, indel). La différence entre les deux mesure ce que notre chaîne perd ou ajoute.

Sans vérité, on sait seulement qu'une différence existe, pas si elle est pire.

Ce test mesure notre chaîne logicielle, pas le laboratoire : les données ouvertes viennent du séquençage d'Illumina. La performance du séquençage et de DRAGEN sur nos propres runs relève de la validation du laboratoire. Rien n'est mesuré hors des régions de haute confiance (environ 10 % du génome), sauf dans les gènes du benchmark CMRG. La justesse de l'annotation et des classifications est couverte par les tests de recherche et la phase 2, pas par la vérité GIAB.

### Localiser un écart

Les fichiers intermédiaires disent quelle étape a causé un écart inexpliqué :

| # | Entre | Un écart ici vient de | Responsable |
|---|---|---|---|
| C1 | VCF DRAGEN individuel → VCF post-traité | `snv-post-processing` | équipe bioinfo, à confirmer |
| C2 | VCF post-traité → StarRocks | l'ETL | Radiant |
| C3 | StarRocks → API | le portail | Radiant |

### C2 : réconciliation VCF → StarRocks

- **Clé :** `chrom-pos-ref-alt` par échantillon, chromosome sans `chr`, position VCF en base 1, allèles tels que dans le VCF (`radiant/tasks/vcf/snv/common.py:38`). StarRocks la stocke dans `snv_variant.locus`, et l'occurrence porte `seq_id` et `task_id`.
- **Champs comparés :** GT et zygotie, AD ref et alt, DP, GQ, FILTER, QUAL, puis les champs de trio (génotypes des parents, origine parentale, mode de transmission).
- **Résultat :** un décompte par catégorie (chargé, écarté par tel filtre, écart inexpliqué), puis la liste des écarts inexpliqués, lisible puisque les données sont publiques.
- **Règle :** chaque écart s'explique par un des filtres ci-dessous. Un écart inexpliqué est un bug.

Filtres attendus de l'ETL, germinal :

| Filtre | Effet | Code |
|---|---|---|
| Enregistrement multiallélique | écarté sans erreur, seul un log de debug le signale : le VCF doit arriver déjà séparé | `radiant/tasks/vcf/snv/germline/process.py:97` |
| Contig hors chr1-22, X, Y, M | écarté | `radiant/tasks/vcf/snv/germline/process.py:28` |
| GT HET ou HOM avec AD_alt de 1 ou 2 | génotype remplacé par UNK, l'occurrence n'est plus porteuse | `radiant/tasks/vcf/snv/germline/occurrence.py:324` |
| GT WT avec AD_ref de 1 ou 2 | génotype remplacé par UNK | `radiant/tasks/vcf/snv/germline/occurrence.py:324` |
| Aucun échantillon porteur | enregistrement écarté de toutes les tables | `radiant/tasks/vcf/snv/germline/process.py:107` |
| Occurrence non porteuse (WT, UNK) | non chargée dans StarRocks | `radiant/dags/sql/radiant/germline_snv_occurrence_insert_partition_delta.sql:96` |
| Allèle `*` | exclu des variants | `radiant/dags/sql/radiant/snv_tmp_variant_insert.sql:29` |
| Locus absent des tables de fréquence | exclu des variants | `radiant/dags/sql/radiant/snv_variant_insert.sql:111` |

Somatique : un enregistrement est écarté si la tumeur ne porte pas l'allèle (`radiant/tasks/vcf/snv/somatic/process.py:95`), avec les mêmes filtres multiallélique et contig.

Points à vérifier avec la réconciliation :

- **AD_alt de 1 ou 2.** Un variant appelé avec si peu de lectures disparaît du cas, ce qui touche les mosaïques à faible couverture. QLIN applique le même seuil, d'après l'analyse de RAD-57, mais la règle doit être assumée et documentée pour les cliniciens. Avec AD_alt = 0, la condition ne s'applique pas et le génotype est gardé tel quel.
- **Tables de fréquence.** Depuis RAD-57, le filtre qualité (GQ ≥ 20, PASS, AD_alt ≥ 3) ne joue plus que sur les décomptes de fréquence (`radiant/dags/sql/radiant/germline_snv_staging_variant_freq_insert.sql:37`). Il faut vérifier que les données de QA ont été rechargées depuis.
- **Valeurs perdues.** Les zéros de DP, GQ, AD et AD total deviennent NULL (`radiant/tasks/vcf/snv/germline/occurrence.py:187`, `:208`). `quality` est stocké en FLOAT dans StarRocks, à confirmer contre le VCF.

### C1 : VCF DRAGEN → VCF post-traité

- Référence : le VCF individuel de DRAGEN de chaque échantillon, comparé à ses génotypes dans le VCF post-traité de la famille.
- Les blocs de référence du gVCF distinguent « homozygote de référence couvert » de « non appelé ». C'est ce qui permet de lire un parent WT dans un trio, et de ne pas prendre une absence dans Radiant pour une absence réelle.
- Le génotypage conjoint peut modifier un appel (un parent re-génotypé) : on compare les génotypes par échantillon, pas seulement la présence du variant.

### C3 : StarRocks → API

- **Nombres, exhaustif :** le décompte de l'API (`/count` des occurrences du cas) égale celui du SQL, sans filtre, puis par chromosome et par filtre.
- **Contenu, par échantillonnage :** les requêtes ciblées de la section suivante.

### La recherche trouve les variants

- Une liste de variants témoins par cas, répartis par type : SNV et indel, HET, HOM et HEM, chrX, intronique et codant, variants ClinVar connus de l'échantillon.
- Pour chaque filtre (gène, conséquence, fréquence, zygotie, panel, mode de transmission, ACMG, Exomiser), on compare le résultat de l'API à un calcul indépendant, `bcftools` sur le VCF ou SQL direct.
- Les vérifications passent par l'API et deviennent ensuite des tests de non-régression.
- Cas critique : le faux négatif, un variant présent qu'un filtre par défaut cache.

### Cas limites hors GIAB

Un petit VCF synthétique couvre ce que GIAB ne garantit pas : multiallélique non séparé, indel long, PAR, chrM, contig alternatif, non-PASS, AD_alt de 1 à 3, génotypes partiels (`./1`). Il se charge en local ou en QA, et chaque ligne a un résultat attendu.

### Outillage

Les tests dbt de `etl/radiant/data_qa/tests/` vérifient la cohérence interne des tables, pas la fidélité au VCF. Sont à écrire : l'export VCF d'un échantillon depuis StarRocks, la comparaison des décomptes SQL et API, et la réconciliation C2, dans l'ETL qui possède le schéma et la QA des données. Le test principal et l'arbitrage utilisent `rtg vcfeval` ou `hap.py`.

### Critères d'acceptation

- Test principal : 100 % des différences classées dans une catégorie attendue.
- Arbitrage : sensibilité et précision de l'export Radiant au plus à X points de celles du VCF DRAGEN, par type (SNV, indel).
- Recherche : 100 % des variants témoins trouvés par chaque filtre qui doit les retourner.

### Confidentialité

Les échantillons 1000 Genomes se lisent librement. L'emplacement des fichiers en QA reste hors du dépôt. Sur un autre cas de QA ou en production, la même réconciliation ne sort que des décomptes par catégorie d'écart, jamais de variant ni d'identifiant.

## Phase 2 : validation clinique

### Rétrospective, à l'aveugle

- **Cas :** des cas résolus dans QLIN, répartis par type (SNV, indel, CNV, de novo, hétérozygote composite, lié à l'X, faible qualité), plus des cas non résolus pour mesurer le bruit et le temps d'analyse.
- **Aveugle :** un analyste autre que celui d'origine, sans accès au rapport QLIN. Aucune interprétation QLIN importée dans Radiant pour ces cas ; une soumission ClinVar du laboratoire peut révéler la réponse, à noter par cas.
- **Classement de chaque variant causal manqué :**
  1. absent des données : échec de la phase 1 ;
  2. présent mais caché par un filtre ;
  3. visible mais non retenu par le clinicien.
- **Mesures :** taux de détection du variant causal, rang dans la liste filtrée, concordance de la classification ACMG, temps d'analyse, découvertes additionnelles. Un troisième évaluateur arbitre les discordances.

### Prospective, en parallèle

- **Prérequis :** pipelines alignés entre QLIN et Radiant (version DRAGEN, bases d'annotation) ; écart sur le FILTER fermé ou documenté. Sinon on compare des entrées différentes, pas l'outil.
- **Pendant l'étude :** version de Radiant et des annotations (gnomAD, ClinVar) figée et notée par cas. QLIN reste la référence du rapport clinique.
- **Comparaison :** variants rapportés, classification, délai ; arbitrage des discordances.

Critère proposé : aucun variant P/LP manqué sans explication.

## Questions ouvertes

- Ces quinze échantillons sont-ils déjà importés dans le portail de QA, et dans quel tenant ?
- Version de DRAGEN des données ouvertes GIAB, comparée à celle de production.
- C1 : notre périmètre ou celui de l'équipe bioinfo.
- La valeur de X, et si le laboratoire a des runs internes de NA12878 ou HG002 à ajouter.
- Le filtre AD_alt < 3 : à confirmer comme règle clinique voulue.
- Nombre de cas et seuils chiffrés de la phase 2.
