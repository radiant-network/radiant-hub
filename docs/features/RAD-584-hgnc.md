# RAD-584 Charger la référence HGNC des gènes

- Ticket : RAD-584 (epic RAD-580). Débloque RAD-581 et RAD-585.
- Sources : https://storage.googleapis.com/public-download-files/hgnc/tsv/tsv/hgnc_complete_set.txt et `withdrawn.txt` au même endroit (CC0, citer « HGNC (RRID:SCR_002827) »).
- Analyse faite sur le fichier du 2026-12-04 : 45 601 lignes, 53 colonnes, `status` = `Approved` partout (le complete set ne contient bien que les gènes approuvés). Comparaisons faites avec les archives 2025-05-06 (époque Ensembl 114, le cache VEP), 2025-12-05 et 2026-10-06.

## But

Joindre les gènes entre tables sans perdre d'information : chaque table qui porte un ENSG, un id NCBI (Entrez), un hgnc_id ou un symbole doit pouvoir obtenir **un seul** `hgnc_id` stable, et le symbole HGNC actuel.

## Modèle retenu

| Table | Où | Contenu | Rôle |
|---|---|---|---|
| `hgnc_v1` | ODL, Iceberg | dernière release, une ligne par gène (mapping ci-dessous) | source |
| `hgnc_withdrawn_v1` | ODL, Iceberg | une ligne par hgnc_id retiré : statut (`Entry Withdrawn` ou `Merged/Split`) et gène(s) de destination | source |
| `hgnc_xref_v1` | ODL, Iceberg | une ligne par paire `(id_type, id, hgnc_id)` vue dans les releases chargées **jusqu'à la version importée**, avec `first_release`, `last_release` | source, QA |
| `hgnc_gene_lookup` | StarRocks | une ligne par `(id_type, id)` → `hgnc_id`, `symbol`, `matched_by` | **la seule table de jointure de l'ETL** |

- Personne ne joint vers une table « gène HGNC » : les tables de gènes reçoivent leur `hgnc_id` par `hgnc_gene_lookup`, puis se joignent entre elles sur `hgnc_id`. Le seul attribut utile, le symbole actuel, est dans la lookup. Pas de copie StarRocks des tables ODL.
- `hgnc_gene_lookup` est construite dans `import_open_data` par un `INSERT OVERWRITE` qui lit directement les trois tables Iceberg, comme `gene_reference_transcript` (bâtie sur `iceberg_ensembl_transcript` + `iceberg_mane`).
- Table et non vue : la règle utilise fenêtres et comptages, une vue serait recalculée dans chaque grosse requête (réannotation de `snv_consequence`) ; ~90 k lignes, coût nul.
- La date de release est enregistrée par `open_data_release`, comme toute source ODL.

### `hgnc_xref_v1`

Recalculée entièrement à chaque import depuis les versions brutes que l'ODL garde (`raw/landing/hgnc/<version>/`), jusqu'à la version importée, donc reconstructible. Une release plus récente déjà déposée (réimport d'une ancienne version, téléchargement en cours) est ignorée : la branche d'une version ne contient jamais de paire postérieure à sa release. Un dossier dont le nom n'est pas une date fait échouer le job. C'est un nouveau mode de lecture dans l'ODL : les jobs existants lisent une seule version, celui-ci lit plusieurs dossiers de version et prend `release_date` dans le nom du dossier (aucune table de contrat n'a de colonne de version, la version n'est que le nom de la branche Iceberg). Chaque release est lue avec son propre en-tête : celle du 2025-05-06 a 54 colonnes (`location_sortable` en plus), une lecture groupée décalerait les colonnes.

```sql
SELECT id_type, id, hgnc_id,
       MIN(release_date) AS first_release,
       MAX(release_date) AS last_release
FROM (
  SELECT 'ensembl' AS id_type, ensembl_gene_id AS id, hgnc_id, release_date FROM hgnc_all_releases WHERE ensembl_gene_id IS NOT NULL
  UNION ALL
  SELECT 'entrez', CAST(entrez_id AS STRING), hgnc_id, release_date FROM hgnc_all_releases WHERE entrez_id IS NOT NULL
) t
GROUP BY id_type, id, hgnc_id
```

- `last_release` = dernière release → paire **actuelle**.
- Taille : 87 631 paires sur 4 releases (~4 Mo brut), la release courante seule en fait déjà ~87,5 k. L'historique ajoute ~50 paires par an. Non remesuré sur les 75 releases chargées depuis le 2021-03-01.
- Limite acceptée : une paire qui disparaît puis réapparaît ne montre pas le trou. Sans effet sur la règle (actuelle ou non).
- Pourquoi dans l'ODL et pas cumulée dans StarRocks : `import_open_data` fait des `INSERT OVERWRITE`, une table recréée perdrait l'historique.

### Règle de remplissage de `hgnc_gene_lookup`

Règle appliquée **une fois**, à la construction de la lookup : pour chaque identifiant qu'une source peut fournir, quel hgnc_id on lui associe. Les jointures de l'ETL ne font que lire le résultat. « Gène encore présent » : son hgnc_id est dans la release courante (`hgnc_v1`). « Suivre la fusion » : si ce hgnc_id est `Merged/Split` dans `hgnc_withdrawn_v1` vers **un seul** gène encore présent, on prend ce gène ; scindé en plusieurs ou retiré sans successeur → pas de ligne.

| Clé (id_type) | Qui cherche avec cette clé | Règle de remplissage | Exemples réels |
|---|---|---|---|
| `ensembl` | `snv_consequence` (lignes Ensembl) | 1. ENSG dans la release courante → son gène. 2. Sinon, paire historique menant à **un seul** gène : ce gène s'il est encore présent, sinon on suit la fusion. 3. Sinon : pas de ligne. | ENSG00000293560 → HGNC:31038 (MYH16) ; ENSG00000002079 → HGNC:31038 par l'historique ; ENSG00000215695 → HGNC:10458 (RSC1A1, fusionné) → HGNC:24578 (DDI2) ; ENSG00000230417, deux gènes aujourd'hui → pas de ligne |
| `entrez` | `snv_consequence` (lignes RefSeq), panels OMIM et HPO | même règle sur l'id NCBI | 84176 → HGNC:31038 |
| `symbol` | panels des tenants | 1. Symbole actuel → ce gène. 2. Sinon, `prev_symbol` d'un seul gène → ce gène. 3. Sinon, en dernier recours, `alias_symbol` d'un seul gène → ce gène, si l'alias n'est ni le symbole actuel ni un ancien symbole d'un gène quelconque (même ambigu). 4. Sinon : pas de ligne. | `MYH16` → HGNC:31038 ; `A1BGAS` → A1BG-AS1 ; `FACD` (BRCA2 ou FANCD2) → pas de ligne ; `BRCC2` (alias de BRCA2 seul) → HGNC:1101 ; `FAD` (alias de BRCA2 et FANCD2) → pas de ligne |
| `hgnc` | panels Orphanet et DDD | deux clés par gène, avec et sans préfixe `HGNC:` (jointure par égalité simple) ; le gène s'il est encore présent, sinon on suit la fusion | `8957` (Orphanet) → HGNC:8957 ; `10458` → HGNC:24578 (DDI2) |

- Un id non résolu (ambigu, gène retiré sans successeur ou scindé, inconnu) **n'est pas écrit dans la lookup** : la jointure de l'ETL (`LEFT JOIN`) donne null, sans erreur et sans deviner.
- Clé primaire `(id_type, id)` : une jointure ne peut pas dupliquer une ligne.
- `matched_by` dit comment l'id désigne le gène : `current` (id ou symbole porté par le gène dans la release courante), `previous` (ancien symbole, paire vue seulement dans une release passée, ou hgnc_id fusionné dans ce gène), `alias` (clé `symbol` seulement). Il sert à signaler les gènes trouvés par alias : un alias court peut être une faute de frappe ou une abréviation du labo (8 660 alias ont 4 caractères ou moins).
- Jointure type côté ETL :

```sql
LEFT JOIN {{ mapping.starrocks_hgnc_gene_lookup }} g
       ON g.id_type = 'ensembl' AND g.id = c.gene_id
```

- Le symbole renvoyé est celui de HGNC **aujourd'hui** : tout le portal affiche le même, quel que soit le cache VEP qui a produit la donnée. Un gène fusionné prend le symbole du gène qui reste ; un gène retiré sans successeur n'a pas de ligne, la consequence garde son `symbol` VEP.

Exemple (MYH16, HGNC:31038) : VEP 114 écrit `ENSG00000002079` ; HGNC a depuis réattribué le gène à `ENSG00000293560` et ne connaît plus l'ancien ENSG. La release courante ne résout rien, `hgnc_xref_v1` a la paire historique unique `ENSG00000002079 → HGNC:31038`, le gène existe toujours → la lookup donne `HGNC:31038`, `MYH16`.

## 1. Fréquence de mise à jour : auto, hebdo dans Radiant

Le fichier passe par l'ODL (source `hgnc`, `UpdateMode.AUTO`), pas par un chargement manuel dans l'ETL (modèle COSMIC) : la mécanique de MAJ auto existe déjà, il n'y a rien à construire.

- **ODL** : le DAG `discover-new-source-versions` tourne chaque jour à 6h. Une source `UpdateMode.AUTO` n'a besoin que d'un `get_latest_version()` (comme DDD/HPO).
- **Radiant** : `reannotate_open_data` tourne chaque samedi et déclenche `import_open_data`, qui saute les sources sans nouveau snapshot. Ajouter `hgnc` aux sources de `import_open_data` suffit → **hebdo de fait**. Dans un environnement qui garde ses sources sur les tables d'avant les contrats (`RADIANT_OPEN_DATA_USE_LEGACY_TABLES`, `*` par défaut), la lookup n'est pas construite, comme `gene_reference_transcript` : à dire dans l'upgrade note.
- **Rythme HGNC** observé dans les archives datées : ~1–2 publications/mois, en début de mois, irrégulier (ex. 12-01 et 12-04, 10-02 et 10-06, rien en novembre). L'hebdo couvre largement.
- **Stratégie de version** : télécharger **la dernière archive mensuelle datée** (`hgnc/archive/archive/monthly/tsv/hgnc_complete_set_YYYY-MM-DD.txt`, trouvée par listing GCS, nouveau mode de découverte dans l'ODL ; le listing public répond sans authentification) plutôt que le fichier live :
  - version = la date → c'est aussi la date de release enregistrée ;
  - URL immuable → rejouable. Les archives ne sont pas purgées : mensuelles depuis le 2021-03-01, trimestrielles depuis le 2020-07-01 ;
  - le `Last-Modified` du live (2026-12-04) = la dernière archive, donc rien n'est perdu.
- **Fichier des retraits** : `withdrawn.txt` est cumulatif (tous les retraits depuis l'origine), il suffit de la dernière version. Archivé aussi par date (`withdrawn_YYYY-MM-DD.txt`), mais pas pour chaque date du complete set (rien au 2026-12-04) : on télécharge le fichier courant. Un retrait plus récent que le complete set chargé est sans effet, la règle regarde d'abord si le gène est encore dans `hgnc_v1`.
- **Historique, rattrapage automatique** : chaque téléchargement `hgnc` dépose aussi le complete set de toutes les releases manquantes dans le brut, depuis le 2021-03-01 (la plus ancienne archive mensuelle) jusqu'à la version traitée. Les données migrées de Qlin ont plus de 5 ans : leurs ids de gènes peuvent être antérieurs au cache VEP. Un seul import suit, sur la version traitée : `hgnc_xref_v1` relit les dossiers déposés jusqu'à cette version. Le premier run fait donc l'amorçage (75 releases au 2026-12-11, ~1,3 Go de brut, toutes avec les trois colonnes lues), les suivants comblent un trou laissé par une panne. Les dossiers du rattrapage ne contiennent que le complete set, sans `withdrawn.txt` : un import sans version prend le dossier le plus récent qui contient les deux fichiers. Plus loin que 2021-03 : les 3 archives trimestrielles (8 mois de plus, autre dossier à lister), puis l'historique Ensembl et NCBI, ticket à part. Le paramètre `history_start` du DAG de téléchargement déplace le point de départ. `version` vide sur un run manuel = la dernière release.
- **Version ancienne à la main** : le tag `latest` suit la dernière version importée, pas la date la plus haute. Un run manuel avec une `version` ancienne remet `hgnc_v1` et la lookup sur cette release ; relancer ensuite sans version.

**Périmètre** : deux repos, `radiant-open-datalake` (source, normalizer Spark, contrats `hgnc_v1`, `hgnc_withdrawn_v1` et `hgnc_xref_v1`, amorçage) puis l'ETL (`hgnc_gene_lookup`, QA). Composants Jira `opendatalake` et `etl`.

## 2. TSV ou JSON : TSV

| | TSV | JSON |
|---|---|---|
| Taille | 17 Mo | 33 Mo |
| Listes | `"a\|b"` entre guillemets (quote CSV par défaut de Spark gère), `split(col, '\\|')` | vrais arrays |
| Colonne manquante | détectable par contrôle du header | **indétectable** : un champ vide est simplement absent du doc, donc colonne retirée ≡ données vides |
| Structure | plate | un seul document Solr (`response.docs`), lecture multiLine + explode |
| Écarts | — | + `uuid`, `curator_notes` ; − 2 colonnes vides dans le TSV |

Le seul gain du JSON (listes typées) ne vaut pas la perte de la détection de format. Dans l'ODL, une colonne chargée absente du fichier fait déjà échouer le job avant toute écriture, sans contrôle à ajouter.

## Mapping TSV → `hgnc_v1`

Noms à valider : ODL `hgnc_v1` et `hgnc_xref_v1` (source `hgnc`), StarRocks `hgnc_gene_lookup`.

| TSV | `hgnc_v1` (ODL) | Transfo |
|---|---|---|
| hgnc_id | hgnc_id string | aucune (`HGNC:5`, forme utilisée par VEP/ClinGen) |
| symbol | symbol string | — |
| name | name string | — |
| locus_group, locus_type | string | — |
| status | string | échec si ≠ `Approved` |
| location | cytoband string | — |
| prev_symbol, alias_symbol | array<string> | split `\|` |
| prev_name, alias_name | array<string> | split `\|` |
| gene_group, gene_group_id | array<string>, array<int> | split `\|` |
| entrez_id | int | tous entiers (vérifié) |
| ensembl_gene_id | string | — |
| mane_select | mane_select_ensembl_id, mane_select_refseq_id | **c'est une paire, pas une liste** (`ENST…\|NM_…`) → 2 colonnes |
| refseq_accession, omim_id, uniprot_ids, ccds_id | array | split `\|` |
| orphanet | int | — |
| date_modified, date_approved_reserved | date | ISO |
| vega, ucsc, ena, pubmed, mgd, rgd, lsdb, 15 bases de niche | **non chargées** | chaque colonne du contrat = un point de casse ; `lsdb` utilise `\|` comme séparateur interne (LRG\|URL) |

## Mapping `withdrawn.txt` → `hgnc_withdrawn_v1`

- Source : https://storage.googleapis.com/public-download-files/hgnc/tsv/tsv/withdrawn.txt (mis à jour en continu) ; archives `hgnc/archive/archive/{monthly,quarterly}/tsv/withdrawn_YYYY-MM-DD.txt`. CC0.
- Fichier du 2026-12-08 : 5 292 lignes, 4 colonnes séparées par tabulation, sans guillemets, toutes les lignes complètes.

| TSV | `hgnc_withdrawn_v1` (ODL) | Transfo | Mesuré |
|---|---|---|---|
| `HGNC_ID` | `hgnc_id` string | aucune | unique |
| `STATUS` | `status` string | échec si ≠ `Merged/Split` ou `Entry Withdrawn` | 3 490 / 1 802 |
| `WITHDRAWN_SYMBOL` | `withdrawn_symbol` string | — | toujours rempli |
| `MERGED_INTO_REPORT(S) (i.e HGNC_ID\|SYMBOL\|STATUS)` | `merged_into_hgnc_ids` array<string> | split `, `, puis 1re partie de `\|` | rempli si et seulement si `Merged/Split` ; 16 lignes avec plusieurs destinations (scissions, ex. S100A8 + S100A9) |
| idem | `merged_into_symbols` array<string> | 2e partie de `\|` | |
| idem (3e partie, statut de la destination) | **non chargé** | la règle vérifie elle-même « encore présent » dans `hgnc_v1` | |

- Aucune chaîne : aucune destination n'est elle-même `Merged/Split`, une seule étape de fusion suffit.
- Aucune destination marquée `Approved` n'est absente du complete set courant ; 39 destinations sont `Entry Withdrawn` → la règle donne null.
- Format différent du complete set (colonnes en majuscules, séparateur `, ` entre destinations) : le contrôle d'en-tête vérifie ces 4 noms exacts.

## Analyse des risques

### 1. Identifiants partagés : unicité id → hgnc_id

Mesuré sur la release courante :

| Clé | Ids | → 1 hgnc_id | → plusieurs |
|---|---|---|---|
| Entrez | 44 618 | 100 % | 0 |
| ENSG | 42 938 | 42 934 | 4, tous lncRNA ou pseudogènes (LINC00595/LINC00856, MIR550A3HG/PRR15-DT, SLC2A9-AS1/AS3, DRD5P2/DRD5P3) |

Dans l'autre sens, un gène HGNC a au plus un ENSG et un Entrez. Les 4 ENSG partagés sont absents de la lookup (null) au lieu de dupliquer les lignes.

Pas de hgnc_id non plus pour les gènes sans nom HGNC (nouveaux lncRNA Ensembl, `LOC…` RefSeq) : normal, à compter en QA.

### 2. Renommage des symboles

Le symbole ne sert plus que pour les **panels tenants** (symboles saisis par le labo, RAD-10). Les panels open data passent par un id (voir « Pour RAD-581 »).

| Cas (release courante) | Nombre | Conséquence |
|---|---|---|
| Ancien symbole → 1 seul gène | 15 679 / 15 765 | résolu |
| Ancien symbole → plusieurs gènes | 86 | null (ex. `FACD` → BRCA2 **ou** FANCD2) |
| Ancien symbole = symbole actuel d'un autre gène | 230 | le symbole actuel gagne ; erreur indétectable si le panel date d'avant le renommage (ex. `AK3`, `ADCY3`, `ERF`) |
| Alias = symbole actuel ou ancien symbole d'un gène | 833 | l'alias est ignoré, le symbole gagne |
| Alias porté par plusieurs gènes | 1 011 | null |
| Alias porté par un seul gène | 41 654 / 43 498 | résolu en dernier recours, `matched_by` = `alias` |

Les trois lignes sur les alias viennent de la revue de code (release du 2026-12-04), non recalculées ici. Stable dans le temps selon la même revue : depuis le 2025-05-06, aucun alias résolu n'a changé de gène ni n'est devenu le symbole d'un autre.

D'une semaine à l'autre, un gène renommé passe de « symbole actuel » à « ancien symbole » et garde le même hgnc_id : pas de changement de résultat, sauf pour les cas ambigus ou réutilisés.

### 3. Gènes retirés ou fusionnés

| Période jusqu'à 2026-12-04 | hgnc_id disparus | dont protein-coding | ENSG changé (même gène) | Entrez changé | Renommés |
|---|---|---|---|---|---|
| 2 mois | 2 | 0 | 31 | 3 | 10 |
| 1 an | 8 | 1 (RSC1A1) | 40 | 19 | 114 |

- Le `hgnc_id` d'un gène qui reste ne change jamais.
- Depuis 2025-05-06, 14 gènes ont quitté HGNC : **9 fusions** (RSC1A1 → DDI2, IPW → SNHG14, HM13-IT1 → HM13, A2MP1 → PZP2P…) et 5 retraits sans successeur (TBXA1R, HILPDA-AS1…). Tout l'historique : 3 490 `Merged/Split`, dont 16 scindés en plusieurs gènes.
- Une fusion ne fait **pas** passer les ids au gène qui reste : HGNC n'a qu'un ENSG par gène, DDI2 garde le sien et l'ENSG de RSC1A1 n'est plus porté par personne. Seuls 2 ids NCBI ont suivi (SLC41A3-AS1 → ALDH1L1-AS1, FOXF2-DT → FOXF2-AS1).
- D'où `hgnc_withdrawn_v1` et l'étape « suivre la fusion » de la règle : RSC1A1 → DDI2. Retiré sans successeur ou scindé → pas de ligne, donc null.
- Condition : le hgnc_id est recalculé à chaque réannotation (voir « Pour RAD-581 »), jamais figé à l'import.

### 4. Cache VEP figé, HGNC qui avance

Le conteneur est en VEP 114.2 ; `vep_cache_version` vient de la config d'infra, supposé 114. Quand HGNC change l'ENSG d'un gène, l'ENSG écrit par VEP 114 n'est plus dans la release courante.

- Depuis 2025-05-06 : 35 ENSG ont disparu de HGNC (21 pseudogènes, 11 ARN non codants, 3 codants : MYH16, RSC1A1, CCL3L1), dont 23 gènes toujours présents avec un ENSG réattribué. Croît de ~25–40 par an tant que le cache VEP ne bouge pas.
- **Résolu par `hgnc_xref_v1`** : sur 4 releases, l'historique récupère 37 ENSG et 30 Entrez. Les 4 paires historiques en conflit (ENSG00000168255, Entrez 100874204, 105374880, 125775236) sont toutes des ids présents dans la release courante, donc résolus par la paire actuelle ; 3 pointaient vers un gène retiré depuis. Aucune vraie ambiguïté (id absent aujourd'hui, deux gènes vivants dans le passé) mesurée sur ces 4 releases ; non remesuré sur les 75 releases depuis le 2021-03-01, où un tel id n'aurait pas de ligne.
- Reste ouvert : un ENSG de VEP 114 qu'aucune release HGNC n'a jamais associé à un gène → null (non mesuré).

### 5. Changement de format : échec silencieux un samedi

- Colonne renommée ou supprimée → le Spark ODL échoue (voulu). HGNC arrête les `.txt` (`.tsv` et `.txt` coexistent depuis 2024-08) → `get_latest_version()` ne trouve rien et la tâche échoue chaque jour.
- Dans les deux cas : pas de nouveau snapshot, le gate Radiant ne voit rien, la lookup garde l'ancienne release. Sans danger pour les données, mais la table vieillit en silence si personne ne regarde les échecs ODL.
- Parade : alerte sur échec des DAG ODL. Aucune n'existe aujourd'hui, pour aucune source : ticket à part.

### 6. Changement de contenu sans changement de format

Réattribution massive d'ENSG ou d'Entrez : rien n'échoue, beaucoup de mappings changent. Seuls les comptages QA le montrent ; un seuil de variation release à release (ex. ±2 % de lignes) est optionnel.

## QA

Mesuré sur la release courante :

- `hgnc_id`, `symbol`, `entrez_id` uniques.
- 4 ENSG partagés par 2 gènes ; 86 prev_symbols et 1 099 alias partagés par plusieurs gènes.
- 43 gènes protein-coding sans Ensembl ; 50 gènes sans ENSG ni Entrez.

- ODL : le job `hgnc` échoue si un `status` n'est pas `Approved`, si une colonne chargée manque, ou si un `hgnc_id` apparaît deux fois dans le complete set (RAD-685 ; sans ce contrôle, la clé primaire de la lookup garderait une des deux lignes en silence). L'ODL n'a pas d'autre validation des données : rien n'est vérifié sur la branche audit du WAP.
- dbt : ne lit que StarRocks. Contrôle `hgnc_gene_lookup` : table non vide, `(id_type, id)` unique, `id_type` et `matched_by` connus, `hgnc_id` au format `HGNC:N`.
- Hors scope : un rapport des ids ambigus exclus de la lookup (ils donnent null, sans erreur).

## Tâches

Une tâche = une PR. Sous-tâches Jira de RAD-584.

| # | Repo | Tâche | Dépend de |
|---|---|---|---|
| 1 | `radiant-open-datalake` | Source `hgnc` (découverte, téléchargement, rattrapage de l'historique), contrats `hgnc_v1`, `hgnc_withdrawn_v1`, `hgnc_xref_v1` | |
| 2 | `radiant-portal-pipeline` | `hgnc_gene_lookup` dans `import_open_data`, création de la table, upgrade note, QA dbt | 1 |
| 3 | `radiant-open-datalake` | Défaut QA RAD-685 : échec du job si un `hgnc_id` apparaît deux fois | 1 |

Ordre de mise en service : déployer 1, laisser passer un premier téléchargement et son import sur chaque environnement (la découverte du lendemain, ou un run manuel sans version), puis déployer 2. Sans les tables `hgnc`, le preflight de `reannotate_open_data` échoue.

## Pour RAD-581 (hors RAD-584)

- **`snv_consequence` stocke le champ `Gene` du CSQ** (`gene_id` : ENSG pour Ensembl, Entrez pour RefSeq, null en intergénique). Déjà lu par `consequence.py`, pas stocké. Champ Iceberg ajouté en dernier, migration StarRocks, upgrade note.
  - Backfill : `Gene` n'existe que dans les VCF, la réannotation relit StarRocks. Options : réimport des VCF ; dérivation SQL une fois (Ensembl : ENST → `ensembl_transcript.gene_id`, exact ; RefSeq : par symbole, au risque des renommages) ; laisser null pour l'ancien.
  - Alternative écartée : ajouter `HGNC_ID` aux `--fields` VEP (`--symbol` le produit déjà) ; change le pipeline bioinfo, et fige le hgnc_id sur le cache VEP.
- **Le hgnc_id se recalcule à chaque réannotation** (`snv_consequence_reannotate.sql`), depuis `gene_id` et la lookup courante, et `hgnc` entre dans le gate de `reannotate_open_data`. Toutes les lignes reflètent alors une seule release HGNC.
- **Panels open data par id**, pas par symbole : les ids sont dans l'ODL mais `*_gene_panel_insert.sql` ne gardent que le symbole.

| Source | Ids dans l'ODL | Clé lookup |
|---|---|---|
| OMIM (`Omim_v1`) | `entrez_gene_id`, `ensembl_gene_id` | `entrez` |
| HPO genes (`HpoGenes_v1`) | `ncbi_gene_id` | `entrez` |
| Orphanet (`Orphanet_v1`) | `HGNC_gene_id` (sans préfixe, ex. `8957`) | `hgnc` |
| DDD (`DDD_v1`) | `hgnc_id` | `hgnc` |

  COSMIC n'a que le symbole (clé `symbol`). Les CNV trouvent leurs gènes par chevauchement de positions avec `ensembl_gene`, dont l'ENSG est disponible (clé `ensembl`). Formats DDD et HPO réels non vérifiés (probablement nombre seul, `NCBIGene:8192`). OMIM : entrées sans Entrez → null. QA possible : id et symbole d'une même source mènent au même hgnc_id.
- **QA** : nombre de consequences avec `gene_id` et sans hgnc_id, par `source`, avec la liste des gènes codants.
- **Hors scope, ticket à part si besoin** : avertir à l'upload d'un panel tenant (ancien symbole, ambigu, gène trouvé par alias d'après `matched_by`) ; recherche de gènes par alias (portal, MCP).

## Non vérifié

- Que l'ODL peut lister le bucket GCS depuis son egress (le listing répond depuis un poste de dev).
- Le rythme HGNC est déduit des noms d'archives, pas confirmé par leur doc.
- La version du cache VEP en production (114 dans la config de test du pipeline). L'ODL n'épingle pas de release Ensembl : la version est saisie à la main, MANE 1.4 la lie à Ensembl 114.
- Que les versions brutes de l'ODL ne sont jamais purgées en production (aucun code ne les supprime).
- Le nombre d'ids menant à deux gènes sur l'historique 2021-03 à 2025-05, et les comptages d'alias de la revue.
