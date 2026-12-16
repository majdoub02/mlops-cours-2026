# ADR-0002 — Expliquer chaque décision par des valeurs SHAP exactes calculées dans l'API

- **Statut :** proposé
- **Date :** 2026-12-16
- **Auteur(s) :** @majdoub02
- **Relu par :** @Roua0000
- **Périmètre :** extension ext/explain-api
- **Liens :** PR ext/explain-api (dépôt majdoub02/mlops-cours-2026), ADR-0001 (socle), ADR-0000 (modèle de format)

## Contexte

Le modèle champion (`scoring-model` v10, régression logistique, seuil 0,8384) prédit le départ
d'un employé (`Attrition = Yes`). Le Lab 8 a établi l'importance **globale** des variables (SHAP,
`OverTime` en tête), mais un RH qui reçoit une alerte veut savoir **pourquoi cette personne** :
c'est une décision individuelle sur un salarié (emploi, annexe III du règlement européen sur l'IA,
et article 22 du RGPD sur les décisions automatisées) pour laquelle une explication lisible sert la
supervision humaine. Contraintes : l'image de l'API ne contient que numpy, onnxruntime, fastapi et
pydantic (pas de sklearn ni de shap, pour rester légère et limiter les CVE) ; le poste de
développement dispose de peu de RAM et n'a pas de GPU ; l'explication ne doit jamais contredire le
modèle réellement servi.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| A. SHAP linéaire exact, recalculé en numpy dans l'API à partir de `explain.json` | Exact pour une régression logistique (somme des contributions = logit) ; aucune dépendance ajoutée ; latence de quelques ms ; vérifiable par test | Valable seulement pour un modèle linéaire ; contributions en log-odds, pas en points de probabilité |
| B. `shap.Explainer` (Kernel ou Linear) dans l'image | Générique, bibliothèque connue | Ajoute shap, sklearn et leurs dépendances à l'image (plus de CVE, image plus lourde) ; KernelExplainer lent par requête |
| C. Contrefactuels (type DiCE) : « que changer pour passer sous le seuil ? » | Actionnable pour l'utilisateur | Non unique, coûteux, peut proposer des changements irréalistes (âge, situation familiale) |
| D. Règles locales (Anchors) | Phrases très lisibles | Approximatif, stochastique, non additif, difficile à tester |
| E. Statu quo (importance globale du Lab 8 seulement) | Aucun travail | N'explique aucune décision individuelle |

## Décision

Nous retenons l'option A. Pour une régression logistique, la valeur SHAP de la variable j vaut
`coef_j × (x'_j − moyenne_de_fond_j)` sur la donnée transformée, agrégée par variable d'origine
(les colonnes one-hot d'une même variable sont sommées). L'export du champion écrit
`packaging/model/explain.json` (4,7 ko : coefficients, médianes, moyennes de fond agrégées, aucune
ligne individuelle) et s'interrompt si le recalcul s'écarte de `predict_proba` du vrai pipeline. L'API
expose `POST /explain?k=5` : les k variables les plus influentes, leur effet et une phrase en français.
La raison principale est l'exactitude sans dépendance : on obtient la même garantie qu'avec shap, sans
l'embarquer. Mesures locales (300 requêtes, une connexion, WSL chargé, `packaging/bench_explain.py`) :
`/explain` à 1 ligne P50 3,0 ms et P95 6,0 ms contre 2,4 et 4,8 ms pour `/predict`.

## Conséquences

- **Positives :** chaque alerte vient avec ses raisons ; la somme `base_value + contributions = logit`
  se vérifie ; la probabilité de `/explain` est celle du modèle ONNX servi ; l'image garde les mêmes
  dépendances ; le calcul coûte quelques millisecondes ; `explain.json` est lié à la version du modèle.
- **Négatives / dette acceptée :** (1) la méthode ne vaut que pour un modèle linéaire : l'export refuse
  un autre modèle et il faudra rouvrir cet ADR si le champion devient un arbre ou un réseau ; (2) les
  contributions sont en log-odds et supposent des variables indépendantes (moyennes de fond) ; (3) une
  explication décrit le modèle, pas la cause réelle du départ (corrélation, pas causalité) ; (4) elle ne
  rend pas la décision plus stable : deux profils à 0,8383 et 0,8387 reçoivent des décisions opposées avec
  des explications presque identiques, donc les cas proches du seuil doivent passer en revue humaine ;
  (5) elle n'établit pas à elle seule la conformité à l'article 22 du RGPD ni au règlement sur l'IA.
  On rouvre la décision si le champion change de famille de modèle ou si une explication contredit
  l'analyse d'équité du Lab 8.
- **Vérification :** `tests/test_explain.py` (additivité exacte, parité avec `shap.LinearExplainer`,
  valeurs manquantes, catégories inconnues) et `tests/test_explain_api.py` (503 sans fichier ou avec une
  autre version, 422, métriques) ; garde-fou de la route qui répond 500 si l'écart avec la probabilité
  ONNX dépasse 1e-4 ; métrique `ml_explanations_total` ; démonstration `packaging/demo_explain.py`
  (0,8335 sans alerte contre 0,8425 avec alerte pour un seul changement de `TotalWorkingYears`).
