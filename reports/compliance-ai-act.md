# Rapport de conformité — AI Act et RGPD — `scoring-model` v10

Binôme : Iheb Majdoub (`majdoub02`) et Roua Khmakhem (`Roua0000`) · Date : 2026-12-15 ·
Système : API `scoring-api` 2.1.5 servie par KServe (InferenceService `scoring-model`,
namespace `scoring`), modèle de prédiction de l'attrition des employés (jeu IBM HR Analytics).

## 1. Classification du risque

**Usage pédagogique (le cas actuel).** Le système n'est ni mis sur le marché ni mis en service
pour décider de la situation de vraies personnes : le jeu IBM HR Analytics est fictif. Aucune
obligation de l'AI Act ne s'applique, et le RGPD ne s'applique pas au jeu de données lui-même
(aucune donnée personnelle réelle).

**Usage réel visé.** Le modèle estime la probabilité qu'un employé quitte l'entreprise. Utilisé en
entreprise, il relèverait de l'annexe III, point 4 de l'AI Act (règlement (UE) 2024/1689) :
emploi et gestion des travailleurs, notamment les systèmes destinés à prendre des décisions
affectant les conditions de la relation de travail, la promotion ou la cessation, ou à
évaluer le comportement et la performance. Si le score influence réellement de telles
décisions, le système est **à haut risque**, y compris lorsqu'un humain prend la décision finale
(position des lignes directrices provisoires de la Commission sur l'article 6). Si le score ne
servait qu'à des statistiques RH agrégées, sans effet sur une personne, la classification
serait à discuter au cas par cas (exception de l'article 6, paragraphe 3). **Par prudence, nous
le traitons comme un système à haut risque.**

**Échéances (vérifiées le 2026-12-15).** Les pratiques interdites (article 5) sont applicables
depuis le 2 février 2025. Le règlement « Digital Omnibus » (UE) 2026/1744, publié au Journal
officiel le 24 juillet 2026 et entré en vigueur le 27 juillet 2026, a reporté les obligations
des systèmes à haut risque de l'annexe III au **2 décembre 2027**. À la date de ce rapport,
ces obligations ne sont donc pas encore applicables, mais un déploiement réel à cette
échéance devra les respecter : la documentation se prépare dès maintenant. Le RGPD, lui, est
déjà applicable, en particulier l'article 22 (décision fondée exclusivement sur un traitement
automatisé), l'article 5 (minimisation) et l'article 35 (analyse d'impact).

## 2. Checklist AI Act

| Obligation (système à haut risque) | Comment le projet y répond | Preuve |
|---|---|---|
| Gestion des risques (art. 9) | Risques identifiés et mesurés : biais (audit Fairlearn par attribut sensible, atténuations comparées), dérive des données (PSI, alertes Prometheus), régression lors d'un déploiement (canary et retour arrière automatique, Lab 7). | `reports/fairness_baseline.txt`, `reports/fairness_mitigated.txt`, `reports/m7/canary-analysis.md`, `monitoring/scoring-alerts.yaml` |
| Données et gouvernance des données (art. 10) | Contrat de données `dataset.yaml` (cible, 30 variables, attributs sensibles `Age`, `Gender`, `MaritalStatus`), versionnement DVC, séparation apprentissage 1176 / test 294 stratifiée, test de proxy des attributs sensibles. Licence du jeu non vérifiée (usage pédagogique). | `dataset.yaml`, `params.yaml`, `dvc.lock`, `reports/fairness_mitigated.txt` |
| Documentation technique (art. 11) | Model Card en 11 sections avec chiffres mesurés sur le champion, rapports de chaque étape de l'audit, journal de bord. | `model-card/model-card.md`, `reports/champion_test_metrics.json`, `docs/journal.md` |
| Journalisation (art. 12) | Journaux de l'API collectés (Loki), métriques par requête (Prometheus), historique des versions du modèle et des runs dans MLflow, historique des déploiements dans Git. | `monitoring/`, `reports/rapport-m7.md`, MLflow (`scoring-model` v10) |
| Transparence (art. 13) | Model Card (usage prévu, limites, usages interdits), importance globale des variables et explications locales rédigées en clair. | `model-card/model-card.md`, `reports/shap_summary_bar.png`, `reports/explanations_local.md` |
| Contrôle humain (art. 14) | **Non implémenté** : l'API renvoie un score et une décision, sans file de revue humaine. Les explications locales et le seuil documenté préparent la revue, mais le processus reste à définir (voir section 4). | `reports/explanations_local.md` (préparation seulement) |
| Exactitude, robustesse, cybersécurité (art. 15) | Exactitude mesurée sur le test (ROC AUC 0,820, rappel 0,404, précision 0,655) ; robustesse suivie par la dérive ; cybersécurité : scan Trivy, ModelScan, ONNX sans code exécutable, RBAC minimal, secrets gérés par External Secrets. | `reports/champion_test_metrics.json`, `reports/trivy_critical.txt`, `reports/modelscan_pickle.txt`, `k8s/rbac-scoring.yaml`, `k8s/mlflow-creds-source.yaml` |

## 3. Preuves produites

- **Sécurité :** `reports/trivy_full.txt` et `reports/trivy_critical.txt` (vulnérabilités de l'image
  du Lab 4), `reports/trivy_distroless.txt` (image durcie), `reports/modelscan_pickle.txt` et
  `.json` (pickle piégé détecté), `reports/modelscan_onnx.txt` (ONNX sans code exécutable).
- **Équité :** `reports/fairness_baseline.{txt,json}` (écarts par attribut sensible),
  `reports/fairness_mitigated.{txt,json}` (cinq stratégies et test de proxy par attribut).
- **Explicabilité :** `reports/shap_summary_bar.png`, `reports/shap_beeswarm.png`,
  `reports/shap_importance.json`, trois `reports/shap_waterfall_*.png` et
  `reports/explanations_local.md`.
- **Performance :** `reports/champion_test_metrics.json` (métriques du champion servi).
- **Documentation :** `model-card/model-card.md` et `model-card/tables-equite.md`.
- **Kubernetes :** `k8s/rbac-scoring.yaml` (identité `scoring-sa` sans jeton monté, lecture d'un
  seul Secret), `k8s/mlflow-creds-source.yaml` (External Secrets, aucune valeur secrète dans Git),
  `k8s/overlays/prod/kustomization.yaml` (ServiceAccount de prod déclaré par Git).

## 4. Écarts identifiés

- **Contrôle humain :** aucun processus de revue n'est implémenté ni prouvable automatiquement.
- **Organisation :** pas de comité d'éthique, pas de conservation de la documentation sur 10 ans,
  pas d'analyse d'impact (RGPD article 35) ni d'information des représentants des salariés.
- **Équité :** pour `MaritalStatus`, le ratio d'acceptation du champion est de 0,80 (limite de la
  règle des 4/5), avec un écart d'erreurs `EO` de 0,27 ; les atténuations testées déplacent ce
  compromis sans le supprimer. Pour `Age`, le ratio est de 0,87 et l'âge est reconstructible
  par des variables proxy (AUC 0,86). Avec 47 départs sur 294 employés et des groupes de 64 à
  226 personnes, les écarts sont indicatifs et non concluants.
- **Données :** jeu fictif, licence non vérifiée, aucune validation sur des données réelles.
- **Mesures :** `reports/metrics.json` (étape DVC `evaluate`) ne décrit pas le champion servi ;
  les métriques de référence sont dans `reports/champion_test_metrics.json`.
- **Exploitation :** le canary sain n'a pas été rejoué au Lab 7 (seul le scénario défectueux,
  avec retour arrière, est documenté), et le webhook d'alerte CT n'a pas été testé.

## 5. Recommandations

Pour un usage réel à haut risque, il faudrait :

1. Réaliser une **analyse d'impact (AIPD, RGPD article 35)** et vérifier si l'analyse d'impact sur
   les droits fondamentaux (AI Act article 27) s'impose au déployeur.
2. Mettre en place un **contrôle humain** réel (revue du score et de ses explications avant toute
   décision, possibilité de contester), compatible avec le RGPD article 22.
3. **Informer et consulter** les salariés concernés et leurs représentants avant la mise en
   service.
4. Mettre en place un système de management de la qualité, conserver la documentation technique
   et les journaux, et enregistrer le système dans la base de données de l'UE.
5. **Surveiller l'équité en production** (taux d'acceptation par groupe exporté vers Prometheus,
   alerte sous le ratio 0,8) et réaliser un audit annuel.
6. Vérifier la licence du jeu de données et valider le modèle sur des données réelles de
   l'organisation avant tout usage.

## Sources

Textes et analyses consultés le 2026-12-15 :

- Règlement (UE) 2024/1689 (AI Act) : https://eur-lex.europa.eu/eli/reg/2024/1689/oj
- Annexe III (haut risque, point 4 emploi) : https://artificialintelligenceact.eu/annex/3/
- AI Act Service Desk, cas d'usage emploi : https://ai-act-service-desk.ec.europa.eu/en/ai-act/annex-3
- Règlement (UE) 2026/1744 « Digital Omnibus » (entrée en vigueur le 27 juillet 2026) :
  https://www.whitecase.com/insight-alert/eu-ai-omnibus-enters-force-amending-ai-act
- Calendrier des obligations (2 décembre 2027) :
  https://cdp.cooley.com/digital-ai-omnibus-delays-key-deadlines-introduces-new-rules/
- Lignes directrices provisoires sur la classification (emploi) :
  https://knowledge.dlapiper.com/dlapiperknowledge/globalemploymentlatestdevelopments/2026/eu-commission-publishes-draft-guidelines-on-high-risk-ai-in-employment
- RGPD, article 22 : https://gdpr-info.eu/art-22-gdpr/
