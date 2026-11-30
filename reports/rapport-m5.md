# Rapport — Lab 5 : serving avec KServe

Binôme : Iheb Majdoub et Roua Khmakhem · Dataset : ibm-hr-attrition · Modèle : `scoring-model` v8 ·
Seuil de décision servi : 0,8384

## 1. Résumé

InferenceService `scoring-model` en mode Knative (Kourier, passerelle `localhost:30080`, en-tête Host),
image `localhost:5001/scoring-api` du Lab 4. Autoscaling KPA sur le débit (`scaleMetric: rps`, cible 200,
de 0 à 5 pods). Canary 90/10 de l'image 2.0.0, promue à 100 % (révision `scoring-model-predictor-00003`).

## 2. Benchmark de latence

| Run | Requêtes | RPS | P50 (ms) | P95 (ms) | P99 (ms) | Erreurs (%) |
|---|---|---|---|---|---|---|
| run_100 | 43689 | 378.3 | 14 | 310 | 710 | 0.00 |
| run_500 | 109228 | 616.4 | 390 | 1900 | 2800 | 0.02 |
| run_1000 | 115582 | 651.5 | 1300 | 2100 | 2900 | 0.01 |

Point de saturation : le débit plafonne autour de 620 à 650 requêtes/s dès 500 utilisateurs et ne monte plus
à 1000, alors que la latence P50 passe de 390 à 1300 ms. run_100 a été mesuré avec un seul processus Locust ;
run_500 et run_1000 avec `--processes 4`. Locust et les pods partagent les CPU d'un poste de 7,8 Go de RAM,
ce qui limite probablement le débit mesuré.

## 3. Scale-up observé

| Run | Pods (max observé) | CPU moyen par pod | Temps pour atteindre ce nombre de pods |
|---|---|---|---|
| run_100 | 4 (premier relevé) | non mesuré | non mesuré |
| run_500 | 5 | non mesuré | non mesuré |
| run_1000 | 5 | non mesuré | non mesuré |

Le nombre de pods vient de l'échantillonnage du KPA toutes les 5 secondes. Après la fin des tests, le service
est revenu à 0 pod (observé à 10:20). Délai de scale-to-zero chronométré : non mesuré · démarrage à
froid (`curl -w`) : non mesuré · metrics-server était absent pendant les runs.

## 4. Analyse canary

- Répartition observée sur 200 requêtes : 173 × 1.0.0 / 27 × 2.0.0.
- Cohérence avec 90/10 : 27 réponses pour la v2 contre 20 attendues, soit un écart de 7, dans la plage
  de variance annoncée (12 à 28).
- Décision : promotion à 100 % (`canaryTrafficPercent: 100`), la v2 répondant correctement
  (`/version` : 2.0.0, modèle 8, mêmes prédictions que la v1 puisque le modèle est identique).

## 5. Points d'amélioration

- Baisser `scaleTarget` ou passer à `scaleMetric: concurrency` : le débit sature bien en dessous de la cible
  de 200 requêtes/s par pod × 5.
- Plusieurs workers uvicorn par pod, batching des requêtes.
- Installer metrics-server avant les tests pour mesurer le CPU par pod.
- Mesurer le démarrage à froid et le délai de scale-to-zero.

## 6. (Optionnel) Comparatif des serveurs et bonus batch

Non mesuré : Triton, BentoML via KServe et bonus batch n'ont pas été exécutés (images volumineuses, débit réseau limité).
