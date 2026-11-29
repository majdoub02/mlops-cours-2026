# Rapport — Lab 4 : packaging du modèle

Binôme : Iheb Majdoub et Roua Khmakhem · Dataset : ibm-hr-attrition · Modèle : `scoring-model` v8 (régression logistique, seuil de décision 0,8384)

## 1. Comparatif des tailles

| Image | Taille | CVE HIGH + CRITICAL |
|---|---|---|
| `scoring-api:naive` | 2 197 035 759 octets (2,2 Go) | 197 (194 HIGH, 3 CRITICAL) |
| `scoring-api:optimized` | 426 372 456 octets (426 Mo) | 54 (54 HIGH, 0 CRITICAL) |
| `scoring-api:bentoml` | 1 412 961 335 octets (1,4 Go) | 97 (97 HIGH, 0 CRITICAL) |

Les totaux Trivy concernent la cible système (Debian 13.8) de chaque image. Aucune autre cible avec des CVE HIGH ou CRITICAL n'apparaît dans les rapports (`reports/trivy_*.txt`). Une première image optimisée pesait 535 Mo, au-dessus du seuil de 500 Mo : la suppression des dossiers `tests`, `__pycache__` et fichiers `.pyi`/`.pyc` dans le stage builder l'a ramenée à 426 Mo.

L'image naïve tourne en `uid=0(root)` et embarque le fichier `.env` (vérifié avec `ls -a`). L'image optimisée tourne en `uid=10001(ml)`, son état de santé est `healthy`, et elle a été tirée depuis le registre local `localhost:5001` puis démarrée avec succès.

## 2. Comparatif des latences

Mesures de `reports/benchmark.md` : 1000 appels par backend après 10 appels de chauffe, x86_64, Python 3.12.15, modèle v8.

| Backend | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---|---|---|
| sklearn_pipeline | 4.570 | 7.789 | 10.587 |
| onnx_python | 0.079 | 0.135 | 0.193 |
| onnx_batch_100 | 0.263 | 0.425 | 0.558 |

ONNX est 57,6 fois plus rapide que le pipeline scikit-learn en prédiction unitaire (P50). Test de charge Locust : non mesuré.

## 3. Interprétation

- **Taille de l'image optimisée** : elle part de `python:3.12-slim` au lieu de `python:3.12` complet, utilise un build multi-stage (seul `/deps` est copié dans l'image finale), n'installe que les dépendances de serving (ni MLflow, ni scikit-learn) et ne copie que les fichiers de la liste blanche du `.dockerignore`. Les plus gros paquets restants sont pandas (75 Mo), onnxruntime (67 Mo) et numpy (43 Mo + 27 Mo de bibliothèques).
- **Latence ONNX** : l'image ONNX n'exécute que le graphe d'inférence, sans le surcoût fixe du pipeline scikit-learn mesuré ici (validation du DataFrame, sélection des colonnes, un appel Python par transformateur). Une décomposition précise de ce surcoût : non mesurée.
- **Image BentoML** : elle pèse 1,4 Go car elle embarque BentoML et scikit-learn ; la répartition exacte du poids n'a pas été analysée (non mesuré). Elle exécute le pipeline scikit-learn, non l'ONNX.
- **Trivy** : l'image optimisée a 54 CVE HIGH et aucune CRITICAL, contre 197 (dont 3 CRITICAL) pour l'image naïve. Les CVE restantes sont dans les paquets Debian de l'image de base, hors de notre code.
- **ModelScan** : le modèle ONNX ne présente aucun problème, mais ModelScan ne le lit pas (fichier ignoré) : l'ONNX est sûr par construction (graphe protobuf déclaratif). Le pickle piégé de démonstration (`malicious.pkl`) est détecté : 1 problème CRITICAL, opérateur `system` du module `posix`.

## 4. Choix recommandé

L'image `scoring-api:optimized` (tag `1.0.0`) : la plus petite (426 Mo), avec le moins de CVE (54, aucune CRITICAL), exécutée par un utilisateur non-root avec un HEALTHCHECK, servant un modèle ONNX qui prédit comme scikit-learn (écart maximal 1,22e-07 sur 294 lignes de test, 100 % de décisions identiques) pour une latence unitaire de 0,079 ms (P50). Le modèle est figé dans l'image : une image correspond à une version de modèle, ce qui facilite le retour arrière.

## 5. Pistes d'amélioration

- Quantization INT8 du modèle ONNX (gain à mesurer : non mesuré).
- Image distroless ou base plus récente pour réduire les 54 CVE HIGH héritées de Debian.
- Remplacer pandas dans l'image de serving (75 Mo) : l'API n'utilise que numpy pour l'inférence.
- Retirer `uvicorn[standard]` au profit d'`uvicorn` pour gagner une vingtaine de Mo environ.
- Précharger le modèle via un Init Container et mesurer la charge avec Locust.
