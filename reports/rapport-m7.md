# Rapport — Lab 7 : monitoring du modèle de scoring

Binôme : Iheb Majdoub et Roua Khmakhem · Dataset : IBM HR Analytics (Attrition) · Date : 2026-12-13

## 1. Architecture déployée

Pile installée dans le namespace `monitoring` : kube-prometheus-stack 91.9.0, Pushgateway 3.9.0,
Loki 18.13.8 (monolithique, stockage éphémère, rétention 72 h) et Alloy 1.13.0. L'API est
instrumentée avec `prometheus-client` 0.24.1. Le webhook de ré-entraînement du Lab 6 n'a pas
été relié dans cette session (voir section 4).

## 2. Instrumentation et dashboard

| Métrique | Type | Labels | Question à laquelle elle répond |
|---|---|---|---|
| `http_requests_total` | Counter | handler, code | Combien de requêtes, avec quel taux d'erreur ? |
| `ml_inference_latency_seconds` | Histogram | model | Quelle latence d'inférence (P95/P99) ? |
| `ml_predictions_total` | Counter | model, version, outcome | Quel taux de décisions positives par révision ? |
| `ml_prediction_score` | Histogram | model | La distribution des scores a-t-elle bougé ? |
| `ml_predictions_by_group_total` | Counter | attribute, group, outcome | Les décisions diffèrent-elles par groupe sensible (Age, Gender, MaritalStatus) ? |
| `ml_model_info` | Info | api_version, model_version, threshold | Quelle version est servie, avec quel seuil ? |

Métriques de drift poussées par le CronJob : `ml_drift_score` (une série par variable, 30 au total),
`ml_drift_detected` et `ml_drift_share`.

Le dashboard `scoring-overview` a trois rangées : SLO (RPS, latence P95/P99, taux de succès),
Modèle (décisions par seconde, taux positif par révision et par groupe, distribution des scores,
version servie) et Drift (PSI par variable, nombre de variables en dérive, volume analysé, âge du
dernier job).

Trafic normal (13:00 à 13:30) : 0 variable en dérive, taux positif d'environ 10 %.

![Dashboard en trafic normal](m7/dashboard-normal.png)

Pendant le drift (13:42 à 14:02) : taux positif d'environ 14,5 %, PSI d'Age et de MonthlyIncome au rouge.

![Dashboard pendant le drift](m7/dashboard-drift.png)

## 3. Alertes

| Alerte | Condition (PromQL) | Durée | Sévérité | Runbook |
|---|---|---|---|---|
| ScoringHighLatency | `scoring:latency_p95:5m{namespace="scoring"} > 0.2` | 5m | warning | monitoring/runbooks.md#scoringhighlatency |
| ScoringErrorBudgetBurn | `(scoring:predict_errors:ratio_rate1h{namespace="scoring"} > (14.4 * 0.005) and scoring:predict_errors:ratio_rate5m{namespace="scoring"} > (14.4 * 0.005)) or (scoring:predict_errors:ratio_rate6h{namespace="scoring"} > (6 * 0.005) and scoring:predict_errors:ratio_rate30m{namespace="scoring"} > (6 * 0.005))` | 2m | critical | monitoring/runbooks.md#scoringerrorbudgetburn |
| ScoringDataDrift | `(ml_drift_detected{model="scoring-model"} == 1) * on (model) group_left () ml_drift_share{model="scoring-model"}` | 5m | warning | monitoring/runbooks.md#scoringdatadrift |
| ScoringPositiveRateShift | `abs(scoring:positive_rate:ratio_rate5m{namespace="scoring"} - scoring:positive_rate:ratio_rate6h{namespace="scoring"}) > 0.05 and scoring:predict_requests:rate5m{namespace="scoring"} > 0.1` | 5m | warning | monitoring/runbooks.md#scoringpositiverateshift |
| ScoringNoReplicaAvailable | `(sum(kube_deployment_status_replicas_available{namespace="scoring", deployment=~"scoring-model-predictor-.*"}) or vector(0)) < 1` | 2m | critical | monitoring/runbooks.md#scoringnoreplicaavailable |
| ScoringDriftJobStale | `time() - max(push_time_seconds{job="scoring-drift"}) > 2700` | 5m | warning | monitoring/runbooks.md#scoringdriftjobstale |

Le seuil de `ScoringPositiveRateShift` est de 0,05 (et non 0,10 comme dans le modèle du cours) : le taux de
base d'IBM HR est d'environ 10 %, un écart de 10 points serait donc inatteignable.

**Pourquoi un burn rate plutôt qu'un seuil brut sur le taux d'erreur ?** Un seuil brut sur 5 minutes
se déclenche sur un pic isolé (un seul timeout sur un trafic faible) et ne voit pas une dégradation
lente qui consomme le budget d'erreur sans jamais franchir le seuil. Le burn rate mesure la vitesse
de consommation du budget sur plusieurs fenêtres (règles d'enregistrement 5 min, 30 min, 1 h, 6 h) :
la fenêtre courte détecte vite, la longue confirme, ce qui réduit les faux positifs et proportionne
l'urgence à la gravité réelle.

Limite de la démo : Slack est simulé par webhook.site. Alertmanager journalise des erreurs
`notify retry canceled` car la réponse du service arrive trop tard, mais les notifications sont bien
reçues (visibles sur webhook.site).

## 4. Démo drift → alerte → ré-entraînement

Heures locales (UTC+1). Le job de drift relit les 5000 requêtes les plus récentes dans Loki (fenêtre 60 min).

| Horodatage | Événement |
|---|---|
| 13:00 à 13:30 | Trafic normal : 31 367 requêtes, 2 erreurs, taux positif 9,7 %. Job : 0/30 variables en dérive, PSI max 0,116 |
| 13:42:16 | Début du trafic dérivé (Age 0,6 et MonthlyIncome 0,5), taux positif environ 14,5 % |
| 13:46:01 | Le CronJob détecte le drift : `ScoringDataDrift` en pending (Age et MonthlyIncome) |
| 13:51 | `ScoringDataDrift` en firing (activeAt + 5 min), part de dérive 6,667 % ; notifications reçues sur webhook.site (répétées toutes les 5 min, vues à 14:36, 14:41, 14:46, 14:51, 14:56) |
| 13:57:28 | Job manuel `manual-run-2` : 2/30 variables en dérive, Age PSI 6,029 et MonthlyIncome PSI 2,370 (seuil 0,25) ; rapport `drift-20261213T125759Z.html` |
| 15:01:35 | Job `manual-run-3` lancé trop tôt (1 min de trafic normal) : 2/30, la fenêtre contenait encore le trafic dérivé. Résultat gardé comme contre-exemple |
| 17:06 | Job `manual-run-4` : 0 requête dans Loki (fenêtre de 60 min dépassée), drift non calculé. Il faut du trafic récent |
| 17:21:05 | Job `manual-run-5` après 6 401 requêtes normales : 0/30 variables en dérive, alerte retombée, `[RESOLVED]` reçu |
| non réalisé | Webhook CT : run KFP non lancé dans cette session |

L'étape 9.4 (ré-entraînement par le webhook du Lab 6) n'a pas été exécutée : elle demande de relancer
KFP et MLflow, et la machine (WSL2 limité à 9 Go) était saturée par la pile de monitoring. Le label
`ct_trigger: "true"` de l'alerte et l'annotation `drift_share` sont en place pour ce raccordement.

![Alerte ScoringDataDrift en firing](m7/alerte-firing.png)

![Notification reçue sur webhook.site](m7/webhook-notification.png)

## 5. Analyse du canary

Scénario du §10.3 : canary de 10 % avec l'image `localhost:5001/scoring-api:2.0.0` (sans `/metrics`),
déployé par `pipelines.gitops deploy --env prod --canary 10 --image localhost:5001/scoring-api --tag 2.0.0 --push`
(commit a554a33). Après 3 minutes de trafic, `monitoring/canary_analysis.py` compare :

- stable `scoring-model-predictor-00006` : 2 791 requêtes, erreurs 0 %, P95 4,9 ms, taux positif 0,101, score moyen 0,469 ;
- canary `scoring-model-predictor-00007` : 0 requête `/predict` observée, non scrapé.

| Garde-fou | Statut | Détail |
|---|---|---|
| observabilité | FAIL | canary non scrapé (up=0) : /metrics absent ou en erreur |
| volume | WAIT | stable 2791 / canary 0 requêtes /predict (minimum 100) |
| erreurs | WAIT | 5xx canary 0,00 % (stable 0,00 %, max 1,00 %) |
| latence | WAIT | P95 indisponible |
| scores | WAIT | histogramme des scores indisponible |
| décisions | WAIT | aucune décision sur une des révisions |

**Décision : ROLLBACK.** Un canary sans observabilité ne doit jamais être promu : on ne peut rien
affirmer sur sa qualité. Commande appliquée : `pipelines.gitops deploy --env prod --canary 100 --push`
(commit 9c5bb69), qui remet l'image de staging `scoring-api:2.1.5`. État final : révision
`scoring-model-predictor-00008` à 100 %, `READY True`, version servie 2.1.5, modèle 10
(`pipelines.gitops status`). Le détail est dans `reports/m7/canary-analysis.md` et `.json`.
Le scénario d'un canary sain (CONTINUE puis promotion) n'a pas été rejoué faute d'une seconde
image instrumentée.

## 6. Améliorations à prévoir

1. **Burn rate multi-fenêtres** : passer à des paires de fenêtres (5 min avec 1 h, 30 min avec 6 h) avec des facteurs différents pour les niveaux page et ticket.
2. **Drift plus robuste** : porter `for` de 5 min à 30 min ou plus en production pour éviter les faux positifs, et surveiller séparément le drift par groupe sensible (Age, Gender, MaritalStatus).
3. **Ré-entraînement automatique** : raccorder l'alerte au webhook du Lab 6 avec une promotion automatique conditionnée par la porte du Lab 5.
4. **Labels réels retardés** : le départ d'un employé n'est connu que des mois plus tard ; collecter ces labels pour suivre la performance réelle (average_precision) et pas seulement le drift.
5. **Journaux** : stockage persistant pour Loki (le stockage éphémère perd les journaux au redémarrage) et fenêtre de lecture du job alignée sur la rétention.
6. **Alerting réel** : un vrai webhook Slack stocké dans un secret géré (Sealed Secrets), et une limite mémoire de Grafana fixée dans les values Helm (1 Gi) au lieu d'un patch manuel.

Notes de lecture des captures : l'axe de la capture Prometheus est en UTC (13:46 et 13:51 en heure locale
correspondent à 12:46 et 12:51). Pendant le drift, le panneau par groupe sensible montre un taux positif de
14,6 % pour les moins de 30 ans contre 5,5 % pour les 30 ans et plus (28,4 % pour les célibataires) : le
décalage de population se retrouve dans les décisions et motive un suivi du drift par groupe (section 6).

Écart connu de `make check-m7` : le contrôle « Dashboard scoring-overview chargé par Grafana » exécute
`test -f` dans le conteneur `grafana`, dont l'image (chart kube-prometheus-stack 91.9.0) ne contient plus
de shell ni de binaire `test`. Le fichier `/tmp/dashboards/scoring-overview.json` est bien présent (vérifié
par `exec -c grafana-sc-dashboard -- ls`, code 0), le ConfigMap `scoring-dashboards` est étiqueté
`grafana_dashboard=1` et le dashboard s'affiche dans Grafana (captures de la section 2).
