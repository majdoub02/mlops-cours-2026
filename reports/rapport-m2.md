# Rapport comparatif — Kubeflow Pipelines vs Airflow (Lab 2)

**Binôme :** Iheb Majdoub et Roua Khmakhem · **Date :** 24 novembre 2026 · **Machine :** Intel Core i5-10300H, 6 CPU, 7,8 Go de RAM, Ubuntu 22.04 sous WSL2 · **Dataset :** ibm-hr-attrition

## 1. Contexte

Nous avons porté le pipeline DVC du Lab 1 vers deux orchestrateurs : un pipeline Kubeflow Pipelines (scoring-pipeline) et un DAG Airflow (scoring_dag). Les deux enchaînent six étapes : ingestion, validation, préparation, entraînement, évaluation et enregistrement dans MLflow. Le dataset est IBM HR Analytics (1 470 lignes, cible Attrition, métrique principale average_precision, seuil de promotion 0,40). Chaque étape s'exécute dans un pod du cluster kind avec la même image du projet (localhost:5001/scoring-pipeline:1.0.0), donc avec le même code que dvc repro. Seule l'orchestration change : KFP transporte des artefacts typés, Airflow passe par un dossier de travail S3 et des XCom. Les deux produisent le même modèle (average_precision 0,5882), enregistré dans scoring-model avec les alias challenger et champion.

## 2. Résultats quantitatifs

| Mesure | KFP | Airflow |
|---|---|---|
| Installation de zéro | non chronométré (contournements nécessaires) | non chronométré (une commande, image préchargée) |
| Premier run réussi | 466 s (5 étapes, sans l'enregistrement) | 119 s |
| Durée d'un run complet | 142 s (sans cache) | 119 s (premier run) |
| Relance avec les mêmes paramètres | 131 s (en cache : ingest-data, validate-data et prepare-features) | 63 s (pas de cache) |
| Hot-reload d'un step | 0.798 s de recompilation, puis upload et run | non mesuré (dossier dags relu environ toutes les 30 s) |
| Lignes de code propres à l'orchestrateur | 283 | 70 |
| Mémoire consommée par l'outil | 3.8 Go (cluster complet : KFP, MLflow, S3) | 1.8 Go (conteneurs airflow) |

## 3. Analyse qualitative

### Developer experience

KFP demande plus de code (composants typés, entrées et sorties déclarées), mais permet de tester tout le pipeline sans cluster avec kfp.local : une erreur de composant se voit en une trentaine de secondes, avant le déploiement. Le DAG Airflow est plus court, mais chaque task doit relire et republier ses fichiers sur S3. Dans les deux cas, modifier le code de src exige une nouvelle image avec un nouveau tag. L'installation a été la partie la plus pénible de KFP : kubectl apply -k expirait après 27 secondes sur le téléchargement des manifestes, nous avons cloné localement les dépôts de KFP et d'Argo Workflows, remplacé l'image SeaweedFS 4.34 par la 4.48 déjà présente sur le nœud, et attendu plus d'une heure de téléchargements (débit mesuré d'environ 177 Ko/s). Airflow s'est installé par une commande.

### Scaling

Les deux outils lancent un pod par étape avec limites de mémoire, retries et timeouts. KFP ajoute le cache des étapes de données : relancer le pipeline a réutilisé les étapes en cache et seul le reste a été ré-exécuté. Airflow n'a pas de cache natif sur ce DAG, et impose des services permanents (base, scheduler, worker) qui coûtent environ 1.8 Go. Notre dataset est trop petit pour conclure sur le débit.

### Debugging

KFP affiche pour chaque step ses artefacts, ses métriques et ses métadonnées. Le tag kfp_run_id relie un run MLflow à son run KFP, et le md5 des données est identique à celui de dvc.lock. Avec Airflow, les logs par task et l'onglet XCom suffisent pour diagnostiquer, mais retrouver l'entrée d'un fichier oblige à parcourir le préfixe S3 du run.

## 4. Recommandation

Nous choisirions KFP pour un pipeline d'apprentissage sur Kubernetes, où l'on veut des artefacts typés, de la traçabilité et du cache sur les étapes coûteuses, à condition de disposer d'un cluster d'au moins 6 Go. Airflow convient mieux pour orchestrer des jobs hétérogènes (ETL, rapports, rafraîchissements) selon un calendrier, avec de nombreuses intégrations, à condition d'accepter ses services permanents. Pour le réentraînement de notre modèle d'attrition, KFP est mieux adapté.

## 5. Limites de la comparaison

Toutes les mesures viennent d'une seule machine (cluster kind, 7,8 Go de RAM) avec un ou deux runs par outil : il n'y a aucune signification statistique, et le second run Airflow, plus court que le premier, n'a pas été expliqué. KFP a été arrêté temporairement pour libérer de la mémoire pendant les tests Airflow, donc les deux outils n'ont pas été mesurés dans des conditions identiques. Le temps d'installation n'a pas été chronométré, et celui de KFP dépend d'un réseau lent. Airflow tournait en Docker Compose avec le CeleryExecutor, pas avec le KubernetesExecutor. Nous n'avons testé ni le parallélisme, ni l'injection de pannes, ni la montée en charge, sur un dataset de 1 470 lignes.
