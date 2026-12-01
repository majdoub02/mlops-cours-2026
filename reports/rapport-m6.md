# Rapport — Lab 6 : CI/CD/CT de bout en bout

Binôme : Iheb Majdoub et Roua Khmakhem · Fork : `majdoub02/mlops-cours-2026` · Dataset : ibm-hr-attrition ·
Image en prod à la fin du lab : `ghcr.io/majdoub02/mlops-cours-2026/scoring-api:2.1.3` · `@champion` : v10

## 1. Architecture

- **CI (GitHub Actions)** : un push ou une fusion sur `main` lance ruff, pytest, la construction de l'image
  `scoring-api`, un test de fumée, puis (sur `main` seulement) la publication sur GHCR. Le job `deploy-staging`
  commite le nouveau tag dans `k8s/overlays/staging`. La CI ne touche jamais au cluster.
- **CD (Argo CD)** : il tire Git toutes les 60 s et applique deux overlays Kustomize : `scoring-staging`
  (namespace `scoring-staging`, scale-to-zero) et `scoring-prod` (namespace `scoring`, canary KServe).
  Auto-sync, prune et selfHeal sont actifs.
- **CT (poste)** : `trigger_ct detect` compare un lot récent à `train.csv` avec Evidently, range le rapport et
  le lot dans MLflow (`scoring-drift`), puis poste l'événement au webhook (jeton Bearer, `127.0.0.1:8095`).
  Le webhook lance `ct-pipeline` dans KFP, suit le run, puis appelle `pipelines/gitops.py`.
- **Qui pousse, qui tire** : la CI et le bot poussent des commits sur `main` ; Argo CD tire Git ; les nœuds tirent
  l'image sur GHCR (package public) ; KFP lit le lot dans MLflow (proxy des artefacts).

## 2. Temps du cycle

Cycle automatique de l'étape 9 (heures locales CET, issues de `git log` et du journal du webhook).

| Étape | Début | Fin | Durée |
|---|---|---|---|
| Dérive détectée → run KFP lancé | 12:17:29 (WAT, `detect`) | non mesuré | non mesuré |
| Pipeline CT (ingest → gate) | non mesuré | non mesuré | non mesuré |
| Commit du modèle `ct:` | | 12:24:12 | |
| Commit du modèle → tag de staging poussé par la CI | 12:24:12 | 12:26:21 | 2 min 09 s |
| Staging servi → canary 10 % | 12:26:21 | 12:27:37 | 1 min 16 s |
| Canary 10 % → promotion 100 % | 12:27:37 | 12:29:25 | 1 min 48 s |
| **Du commit `ct:` à la promotion** | 12:24:12 | 12:29:25 | **5 min 13 s** |

Le début de `detect` est relevé en WAT sur le poste (12:17:29) : l'écart de fuseau avec les horodatages Git
n'a pas été normalisé, la durée du pipeline CT n'est donc pas chiffrée. Étape dominante parmi celles mesurées :
la CI (2 min 09 s), puis la promotion.

## 3. Gates et décisions

- Gate de promotion (KFP, `promotion-gate`) : la v10 a été promue (`@champion` = 10, run `06a50b9d` SUCCEEDED).
  Chiffres de la gate (average_precision et coût métier du challenger et du champion) : non mesurés dans ce
  rapport. Le champion précédent v9 portait `average_precision` 0,5882 et `business_cost` 37.
- Les versions 7, 8 et 9 affichent la même `average_precision` (0,5882). Le lot dérivé est le jeu brut dont
  8 variables numériques sont multipliées par une constante (×1,5), et la standardisation du modèle annule cette
  transformation : le ré-entraînement ne change pas le modèle. Le cycle valide donc le mécanisme (détection,
  gate, publication), et non un gain de performance.
- Un premier lot en ×2 a été refusé par la gate de données Great Expectations (6 expectations en échec,
  dont `Age`, `DailyRate`, `DistanceFromHome`) : le run bbb1ae4e a échoué sur `validate-data`, comme prévu.
- Canary : 10 % puis promotion à 100 % par commits (`a160c9c`, `8c8c5a9`). L'analyse du canary est naïve
  (50 prédictions sans erreur). Contrôle final : 20 réponses sur 20 en `2.1.3`, modèle 10.

## 4. Points d'attention

- Sécurité du webhook : jeton Bearer dans `.env` (ignoré par Git), écoute limitée à `127.0.0.1`, un seul
  ré-entraînement à la fois et 10 minutes minimum entre deux.
- Le bot pousse directement sur `main` avec les droits de l'utilisateur, sans relecture humaine.
- Retour arrière : `gitops canary 0` ou `rollback` (un commit), la révision précédente reste chaude.
- Secrets : le jeton du webhook et les identifiants S3 sont dans `.env`, jamais dans Git. Le dépôt et le package
  GHCR ont été rendus publics pour qu'Argo CD et les nœuds puissent les lire.
- Fragilité observée : les port-forwards et le webhook tombent à chaque redémarrage de WSL. Deux runs ont échoué
  (un lot ×2 refusé par la gate de données, un run interrompu), et un pod KFP est resté en `Unknown`.

## 5. Différences avec la prod

- Secrets gérés par un coffre (External Secrets) plutôt que `.env`.
- Webhook et bot dans le cluster avec un jeton limité ; PR relue plutôt que commit direct sur `main`.
- Environnements séparés, audit, métriques métier et données réellement récentes et étiquetées : le lot de
  dérive est ici simulé à partir des données d'entraînement.
- Analyse du canary par métriques (Lab 7) au lieu de 50 prédictions.

## 6. Captures d'écran

À joindre au dépôt dans `reports/` : Argo CD (Applications Synced/Healthy), run `ct-pipeline` réussi dans KFP,
onglet Actions (run vert de `main`), `kubectl get isvc -n scoring` pendant le canary.
