# Model Card — `scoring-model` v10 (départs volontaires d'employés, IBM HR Analytics)

Binôme : Iheb Majdoub et Roua Khmakhem · Dataset : `ibm-hr-attrition` · Date : 2026-12-15 ·
Statut : prototype pédagogique, jamais mis en production.

> Format : Mitchell et al., *Model Cards for Model Reporting* (FAT* 2019), sections 1 à 9,
> complétées par la sécurité de la chaîne (section 10) et le cadre réglementaire (section 11).
> Chiffres issus de `reports/champion_test_metrics.json`, `reports/fairness_baseline.json`,
> `reports/fairness_mitigated.json` et `reports/shap_importance.json`.

## 1. Détails du modèle

- **Nom / version** : `scoring-model` version 10, alias `champion` du Registry MLflow, run `71a6b6a2c61c4ed7a378b140c339cc37`.
- **Type** : Pipeline scikit-learn : prétraitement défini par `dataset.yaml` (23 variables numériques, 7 catégorielles), puis régression logistique (`C = 0,1`, `class_weight = balanced`, `random_state = 42`).
- **Sortie et décision** : probabilité P(`Attrition` = `Yes`). Un employé est signalé « à risque de départ » quand P ≥ **0,8384**, le seuil qui minimise le coût métier (coût d'un faux négatif = coût d'un faux positif = 1), enregistré comme paramètre `decision_threshold` du run.
- **Artefacts** : modèle skops dans le Registry ; export ONNX (opset 17, sha256 `7c83bec2ab652f725df0116a090ce87d281986c80dce2bd9f86625b3e1a05fd7`, exporté le 2026-12-01) ; image Docker `scoring-api`.
- **Traçabilité** : données et pipeline versionnés avec DVC, runs et modèles dans MLflow, code dans Git (dépôt `majdoub02/mlops-cours-2026`).
- **Auteurs / contact / licence** : Iheb Majdoub et Roua Khmakhem, cours MLOps 2026 ; contact via GitHub (`majdoub02`). Données : IBM HR Analytics Employee Attrition & Performance (jeu fictif créé par des data scientists d'IBM) ; licence **non vérifiée**, usage pédagogique uniquement.

## 2. Usage prévu

- **Usage primaire** : démonstration d'un cycle MLOps complet (entraînement, packaging, serving, monitoring, audit). Dans le scénario d'étude : repérer des employés à risque de départ pour déclencher une mesure de rétention volontaire (entretien, aménagement du poste).
- **Utilisateurs visés** : étudiants et enseignant du cours ; dans le scénario, une équipe RH supervisée par un humain.
- **Usages interdits (hors périmètre)** :
  1. Prendre automatiquement une décision défavorable pour un employé (licenciement, refus de promotion, de formation ou de prime) à partir du score.
  2. Cibler ou traiter différemment des groupes selon l'âge, le sexe ou la situation familiale.
  3. Appliquer le modèle à une autre entreprise, un autre pays ou une autre période que celle des données d'entraînement.
  4. Utiliser le score en recrutement ou pour évaluer la performance d'une personne.
  5. Communiquer le score à l'employé ou à son responsable sans accompagnement humain.

## 3. Facteurs

- **Attributs sensibles** (section `sensitive` de `dataset.yaml`) : `Age` (tranches `<30` et `>=30`), `Gender`, `MaritalStatus`.
- **Le modèle les utilise-t-il directement ?** Oui : les trois sont des variables d'entrée. Rang d'importance SHAP sur 30 variables : `MaritalStatus` 10e (0,236), `Age` 17e (0,150), `Gender` 20e (0,132).
- **Proxies** (test de proxy, AUC pour deviner le groupe sans la colonne) : `Age` 0,86 (`TotalWorkingYears` 0,85, `MonthlyIncome` 0,76, `JobLevel` 0,74) ; `MaritalStatus` 0,79 (presque entièrement `StockOptionLevel`, 0,79 seule) ; `Gender` 0,51 (aucun proxy). Retirer la colonne ne suffit donc pas pour l'âge et le statut marital.
- **Facteurs d'environnement** : les données proviennent d'une seule entreprise fictive. La dérive simulée aux Labs 3 et 7 (main-d'œuvre plus jeune, moins payée) montre que la population peut se déplacer et déplace les taux par groupe.

## 4. Métriques

### Performance globale (jeu de test, seuil 0,8384)

| Mesure | Valeur |
|---|---|
| ROC AUC | 0,820 |
| Précision moyenne (average precision) | 0,595 |
| Précision | 0,655 |
| Rappel | 0,404 |
| F1 | 0,500 |
| Accuracy | 0,871 |
| Taux de signalement | 9,9 % |
| Coût métier (FN = FP = 1) | 38 |
| Référence « tout signaler » | 247 |
| Référence « ne rien signaler » | 47 |

Matrice de confusion : 237 vrais négatifs, 10 faux positifs, 28 faux négatifs, 19 vrais positifs.

### Performance par groupe

Un tableau par attribut sensible (généré depuis `reports/fairness_baseline.json`) :

#### Age

| Groupe | n | Défaut réel | Refus [IC 95 %] | TPR | FPR | Coût/demande |
|---|---|---|---|---|---|---|
| <30 | 68 | 25% | 19% [10% ; 29%] | 47% | 10% | 0.21 |
| >=30 | 226 | 13% | 7% [4% ; 11%] | 37% | 3% | 0.11 |

#### Gender

| Groupe | n | Défaut réel | Refus [IC 95 %] | TPR | FPR | Coût/demande |
|---|---|---|---|---|---|---|
| Female | 116 | 14% | 9% [4% ; 14%] | 44% | 3% | 0.10 |
| Male | 178 | 17% | 11% [6% ; 15%] | 39% | 5% | 0.15 |

#### MaritalStatus

| Groupe | n | Défaut réel | Refus [IC 95 %] | TPR | FPR | Coût/demande |
|---|---|---|---|---|---|---|
| Divorced | 64 | 6% | 2% [0% ; 6%] | 25% | 0% | 0.05 |
| Married | 133 | 14% | 5% [2% ; 10%] | 28% | 2% | 0.11 |
| Single | 97 | 26% | 22% [13% ; 29%] | 52% | 11% | 0.21 |

### Indicateurs d'équité

| Attribut | Écart de parité | Ratio d'acceptation (règle des 4/5) | Écart equalized odds |
|---|---|---|---|
| Age | 0,120 | 0,870 | 0,104 |
| Gender | 0,021 | 0,978 | 0,050 |
| MaritalStatus | 0,201 | **0,796 (sous 0,8)** | 0,270 |

## 5. Données d'évaluation

294 employés (jeu de test stratifié sur la cible, produit par l'étape `prepare`, graine 42), dont 47 départs (16 %). Effectifs par groupe : `Age` 68 (`<30`) et 226 (`>=30`) ; `Gender` 116 (Female) et 178 (Male) ; `MaritalStatus` 64 (Divorced), 133 (Married) et 97 (Single). Avec seulement 47 départs et des groupes de quelques dizaines de personnes, les intervalles de confiance sont larges (ex. 13 % à 29 % pour les célibataires) : les écarts sont indicatifs, pas des preuves.

## 6. Données d'entraînement

Source : IBM HR Analytics Employee Attrition & Performance, jeu **fictif** créé par des data scientists d'IBM et diffusé sur Kaggle (copie dans `majdoub02/ibm-hr-data`). 1 470 employés au total, dont 1 176 pour l'entraînement. Aucune date réelle (l'horodatage `2026-01-01` du pipeline est fictif). Licence non vérifiée. Représentativité : nulle pour une population réelle, puisque les données sont synthétiques. Qualité des attributs sensibles : `Gender` binaire, `MaritalStatus` à trois modalités, `Age` numérique découpé à 30 ans pour l'audit.

## 7. Analyse quantitative

**Disparités observées** (au seuil 0,8384) : `MaritalStatus` est le cas le plus marqué. Les célibataires sont signalés à 22 % (IC 13-29 %) contre 5 % pour les mariés et 2 % pour les divorcés, avec un ratio d'acceptation de 0,796 (sous la règle des 4/5) et un écart equalized odds de 0,27 : 11 % des célibataires qui restent sont signalés à tort, contre 0 à 2 % ailleurs. `Age` : 19 % pour les moins de 30 ans contre 7 %, ratio 0,87, à surveiller. `Gender` : aucun effet détectable (9 % contre 11 %, ratio 0,978). Une partie des écarts reflète des taux de départ réels différents (26 % chez les célibataires contre 6 % et 14 %).

**Atténuations comparées** (`reports/fairness_mitigated.txt`) :

| Attribut | Stratégie | Coût | Δ coût | Ratio d'acceptation | Écart EO | Attribut en production |
|---|---|---|---|---|---|---|
| MaritalStatus | Champion | 38 | — | 0,80 | 0,270 | oui |
| MaritalStatus | Sans la colonne | 37 | -2,6 % | 0,92 | 0,320 | non |
| MaritalStatus | ThresholdOptimizer | 43 | +13,2 % | 0,98 | 0,210 | oui |
| MaritalStatus | ExponentiatedGradient | 42 | +10,5 % | 0,95 | 0,090 | non |
| Age | Champion | 38 | — | 0,87 | 0,104 | oui |
| Age | Sans la colonne | 35 | -7,9 % | 0,94 | 0,153 | non |
| Age | ThresholdOptimizer | 37 | -2,6 % | 0,97 | 0,021 | oui |
| Age | ExponentiatedGradient | 35 | -7,9 % | 0,96 | 0,053 | non |

Les écarts de coût correspondent à quelques erreurs sur 294 demandes (3 pour -7,9 %) : ils sont dans le bruit de l'échantillon. Retirer la colonne ne réduit pas l'écart equalized odds (il augmente pour `Age` et `MaritalStatus`) à cause des proxies. ThresholdOptimizer applique un seuil différent selon le groupe au moment de la décision ; ExponentiatedGradient n'utilise pas l'attribut en production, mais ses décisions sont tirées au sort entre plusieurs modèles.

**Décision retenue** : aucune atténuation n'est déployée dans ce prototype. Recommandation : ré-entraînement sous contrainte (ExponentiatedGradient), prioritaire pour `MaritalStatus` (écart EO de 0,27 à 0,09 pour +4 erreurs), à valider sur davantage de données avant tout usage réel.

**SHAP** (`reports/shap_importance.json`, régression logistique, contributions en log-odds) : variables les plus influentes : `OverTime` (0,555), `YearsSinceLastPromotion` (0,334), `EnvironmentSatisfaction` (0,331), `NumCompaniesWorked` (0,325), `YearsWithCurrManager` (0,320). Cas locaux (`reports/explanations_local.md`) : l'employé 478 est signalé (P = 0,987) surtout à cause d'`OverTime = Yes` ; dans l'accord net de l'employé 1804 et le cas limite de l'employé 1173 (P = 0,835, juste sous le seuil), un attribut sensible (`Gender`, `MaritalStatus = Single` à +0,34) figure parmi les trois premiers motifs. Le test contrefactuel (un seul attribut sensible modifié) ne fait basculer aucune de ces trois décisions.

## 8. Considérations éthiques

Les données sont synthétiques : les corrélations entre statut marital, âge et départ n'ont pas de valeur de preuve. Sur de vraies données, ces corrélations refléteraient des situations de vie (charges familiales, ancienneté) et un usage du modèle pourrait mener à une discrimination directe (attribut utilisé) ou indirecte (proxies comme `StockOptionLevel`). Coût social des erreurs : un faux positif (10 employés sur 247) expose une personne qui ne partait pas à une stigmatisation ou à un traitement différencié ; un faux négatif (28 départs sur 47) rend l'outil peu fiable pour la rétention. SHAP décrit le modèle, pas une causalité : « les heures supplémentaires augmentent le score » ne dit pas qu'en supprimer évite un départ.

## 9. Mises en garde et recommandations

**À ne pas faire** : voir les usages interdits (section 2) ; ne pas présenter le score comme une probabilité calibrée de départ individuel ; ne pas lire les écarts de groupes de moins de 100 personnes comme des preuves. Le fichier `reports/metrics.json` (pipeline DVC) ne décrit pas le champion servi (rappel 0,23 contre 0,40) : s'appuyer sur `reports/champion_test_metrics.json`.

**Avant tout usage réel** : données réelles et licence vérifiée ; évaluation sur un échantillon plus grand avec intervalles de confiance ; décision explicite sur l'atténuation de `MaritalStatus` ; supervision humaine de chaque décision (RGPD art. 22) ; consultation des représentants du personnel ; suivi de la dérive et des écarts par groupe en production.

## 10. Sécurité de la chaîne

- **Vulnérabilités de l'image (Trivy 0.75.0, `--severity HIGH,CRITICAL`).** Image du Lab 4
  `scoring-api:1.0.0` (Debian 13.8) : 56 HIGH et 0 CRITICAL (`reports/trivy_critical.txt`), dont
  9 avec un correctif disponible. Image durcie `scoring-api:distroless` (base
  `dhi.io/python:3.12-debian13`, utilisateur 65532, sans shell) : 17 HIGH et 0 CRITICAL, dont 16
  dans le système d'exploitation et 1 dans `setuptools` 70.3.0 (CVE-2025-47273, corrigée en 78.1.1 : mise à jour possible dans le stage de build) (`reports/trivy_distroless.txt`),
  soit une réduction d'environ 70 %. Il reste des vulnérabilités HIGH : l'image est moins
  exposée, pas exempte de risque.
- **Format du modèle (ModelScan 0.8.8).** Un pickle piégé est détecté (1 CRITICAL, opérateur
  `system` du module `posix`, code retour 1) ; le modèle servi est un **ONNX** (graphe
  déclaratif sans code exécutable, ignoré par ModelScan : code retour 3). Le modèle du Registry,
  au format skops, ne demande que le type `numpy.dtype` hors liste de confiance.
- **Droits Kubernetes (RBAC).** L'API tourne sous le ServiceAccount `scoring-sa`, sans jeton
  d'API monté, avec un Role qui ne permet que de lire (`get`) le Secret `s3-credentials` : créer
  des pods et lister les secrets sont refusés. Le changement passe par Git (Argo CD) et ne
  s'applique qu'à la fusion de la PR du lab.
- **Gestion des secrets.** Les identifiants S3 sont synchronisés par External Secrets Operator
  (v2.11.0, SecretStore `course-secrets`, ExternalSecret `SecretSynced`, rafraîchissement 1 min)
  depuis le namespace `storage`, qui joue le rôle du coffre. Aucune valeur secrète n'est dans Git,
  et le Secret supprimé est recréé en moins de 10 secondes.

## 11. Cadre réglementaire

- **AI Act (règlement (UE) 2024/1689).** Utilisé réellement pour décider de la situation
  d'employés (promotion, conditions de travail, cessation, évaluation), ce système serait un
  système **à haut risque** (annexe III, point 4 : emploi et gestion des travailleurs), même si
  un humain valide la décision. Les obligations de l'annexe III s'appliquent à partir du
  **2 décembre 2027** (règlement (UE) 2026/1744). Dans le cadre pédagogique actuel (données
  fictives), aucune obligation ne s'applique.
- **RGPD.** Une décision fondée exclusivement sur ce score et produisant un effet significatif
  sur une personne serait soumise à l'article 22 (intervention humaine, droit de contester) ;
  un déploiement réel exigerait une analyse d'impact (article 35). Les attributs `Age`,
  `Gender` et `MaritalStatus` appellent une vigilance particulière contre les discriminations.
- **Détail et écarts :** voir `reports/compliance-ai-act.md`.
