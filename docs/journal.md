# Journal de bord du binôme

<!--
Mode d'emploi (à garder en tête du fichier) :
- Une entrée par séance (et par session de travail importante hors séance), la plus récente en bas.
- 3 à 5 lignes : qui a piloté, ce qui a été fait, ce qui a bloqué ou ce qui a été appris,
  la prochaine étape. Pas de roman : c'est un outil de pilotage, pas un rapport.
- Titre d'entrée au format exact « ## S<n> — AAAA-MM-JJ — <sujet> » (date réelle) :
  le pré-contrôle de rendu (make check-m10) compte les entrées datées.
- Liez les PR, issues et ADR (#12, docs/adr/0003-...). Les problèmes non résolus restent
  visibles : c'est précisément ce qui aide l'enseignant à vous débloquer.
- L'entrée d'exemple ci-dessous (date AAAA-MM-JJ) n'est pas comptée ; supprimez-la
  quand vous aurez écrit la vôtre.
-->

**Binôme :** [À compléter : @pseudo-github-1 (Prénom Nom), @pseudo-github-2 (Prénom Nom)]
**Repo :** [À compléter : https://github.com/VOTRE_USER/mlops-cours-2026]
**Dataset :** [À compléter : german-credit (fil rouge) ou nom du dataset validé + lien de l'issue]
**Extensions :** [À compléter à la S8 : @pseudo-1 → ext/<nom> · @pseudo-2 → ext/<nom>]

## S0 — AAAA-MM-JJ — Exemple d'entrée (à supprimer)

- **Pilote / copilote :** @alice / @bob
- **Fait :** Lab 1 étapes 1 à 5 ; `dvc push` OK ; premier run MLflow dans l'expérience `scoring` (#3).
- **Bloqué / appris :** `dvc push` refusé (identifiants absents de `.dvc/config.local`, corrigé).
- **Prochaine étape :** Bob pilote le Lab 1 étapes 6-8 ; ouvrir l'ADR 0001 (métrique de promotion).

<!-- Vos entrées commencent ici. Modèle :

## S1 — AAAA-MM-JJ — Lab 0 : setup

- **Pilote / copilote :**
- **Fait :**
- **Bloqué / appris :**
- **Prochaine étape :**

-->

## S4 — 2026-11-29 — Lab 4 : packaging du modèle

- **Pilote / copilote :** Iheb / Roua
- **Fait :** export ONNX du champion v8 (parité sklearn/ONNX : écart max 1,22e-07, 100 % de décisions identiques) ; API FastAPI au schéma généré depuis `dataset.yaml` ; image multi-stage non-root de 426 372 456 octets, poussée en `localhost:5001/scoring-api:1.0.0` ; benchmark (sklearn P50 4,570 ms, ONNX 0,079 ms) ; BentoML, Trivy, ModelScan ; `make check-m4` 16/16.
- **Bloqué / appris :** l'export MLflow se bloquait, car les URLs présignées pointent vers `s3.storage`, injoignable depuis WSL ; contourné avec `MLFLOW_ENABLE_*_MULTIPART_DOWNLOAD=false`. La première image optimisée pesait 535 Mo (seuil 500) ; ramenée à 426 Mo en supprimant tests, `__pycache__` et `.pyi` dans le builder. Erreur « getting credentials » de Docker contournée avec `DOCKER_CONFIG` temporaire.
- **Prochaine étape :** fusionner la PR du Lab 4, puis Lab 5 (serving) ; vérifier l'état du Lab 3.

## S5 — 2026-11-30 — Lab 5 : serving KServe

- **Pilote / copilote :** Iheb / Roua
- **Fait :** KServe, Knative et Kourier installés ; InferenceService `scoring-model` (image Lab 4) ; autoscaling KPA (rps, cible 200, 0 à 5 pods) ; image 2.0.0 avec `/version` ; canary 90/10 (173/27 sur 200 requêtes) puis promotion ; Locust 100/500/1000 utilisateurs.
- **Bloqué / appris :** `Connection refused` au premier appel : démarrage à froid après scale-to-zero. Runs Locust faussés par KFP relancé en cours de test, puis refaits avec KFP en pause et `--processes 4`. metrics-server absent du cluster pendant les runs.
- **Prochaine étape :** fusionner la PR, puis Lab 6 (CI/CD).

## S6 — 2026-12-01 — Lab 6 : CI/CD/CT

- **Pilote / copilote :** Iheb / Roua
- **Fait :** CI GitHub Actions (tests, image, GHCR, tag de staging) ; Argo CD (staging et prod, selfHeal vérifié) ; webhook CT, `ct-pipeline` et gate de promotion ; cycle complet dérive → v10 → staging → canary 10 % → 100 % (image 2.1.3) ; `make check-m6` 16/17 (1 SKIP, `gh` absent) avant le rapport.
- **Bloqué / appris :** dépôt et package GHCR à rendre publics ; jeton `CT_WEBHOOK_TOKEN` absent de `.env` ; lot ×2 refusé par la gate de données ; port-forwards et webhook coupés par les redémarrages de WSL.
- **Prochaine étape :** fusionner la PR du rapport, puis Lab 7 (monitoring).

## S7 — 2026-12-13 — Lab 7 : monitoring et observabilité

- **Pilote / copilote :** Iheb / Roua
- **Fait :** API instrumentée (Prometheus, journal JSON, PR #10) ; kube-prometheus-stack, Pushgateway, Loki, Alloy ; PodMonitor, 6 alertes, AlertmanagerConfig, dashboard `scoring-overview` ; CronJob Evidently (PSI) ; démo drift (Age PSI 6,03 et MonthlyIncome PSI 2,37, alerte firing, retour à 0/30 après trafic normal) ; canary défectueux 2.0.0 : ROLLBACK, retour à 2.1.5 (révision 00008).
- **Bloqué / appris :** pip en ResolutionImpossible pour l'image de drift, réglé par `constraints.txt` ; cluster saturé (workers NotReady), WSL passé à 9 Go ; Grafana OOMKilled, limite portée à 1 Gi ; job de drift lancé trop tôt ou après la fenêtre Loki de 60 min : il faut du trafic récent ; erreurs de notification Alertmanager vers webhook.site (réponse tardive). Étape 9.4 (webhook CT) non exécutée, faute de ressources.
- **Prochaine étape :** fusionner la PR, puis `make check-m7` ; ensuite Lab 8 (gouvernance et équité).

## S9 — 2026-12-17 — Extension ext/batch-scoring

- **Pilote / copilote :** Roua / Iheb
- **Fait :** Job Kubernetes de scoring batch (S3 par morceaux, règles GX ligne à ligne, modèle `@champion`, Pushgateway), 7 tests, ADR-0003, PR #14 relue par Iheb puis fusionnée. Démo sur le cluster : 297 lignes = 294 scorées + 3 rejetées, rejeu identique, 50/50 décisions identiques à KServe (écart max 5e-7). Réponses à la relecture (PR #15) : `predictions.csv` toujours écrit, fichier vide arrêté avec le code 2, mémoire de pointe mesurée (145 Mo à ×10 comme à ×100 avec des morceaux de 1 000 lignes, 494 Mo pour le fichier entier), bonne variable MLflow documentée.
- **Bloqué / appris :** `MLFLOW_ENABLE_PROXY_MULTIPART_DOWNLOAD=false` est sans effet (valeur par défaut) ; c'est `MLFLOW_ENABLE_MULTIPART_DOWNLOAD=false` qui fait passer le téléchargement par le serveur depuis le poste. Une affirmation d'ADR doit être mesurée : le benchmark ne relevait que le débit.
- **Prochaine étape :** fusion de la PR #15 après relecture ; page de l'extension dans `docs/rapport-technique.md`.
