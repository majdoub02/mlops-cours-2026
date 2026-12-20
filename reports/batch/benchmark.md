# Benchmark du scoring batch : débit et mémoire

Source : 1470 lignes de test, rééchantillonnées avec remise.
Chaque ligne du tableau est un processus neuf (mémoire de pointe = ru_maxrss).

| Run | Lignes | Morceau | Durée (s) | Lignes/s | Mémoire de pointe (Mo) |
|---|---|---|---|---|---|
| x100_c1000 | 147000 | 1000 | 12.076 | 12173.0 | 145.1 |
| x100_c10000 | 147000 | 10000 | 4.249 | 34592.7 | 190.9 |
| x100_c50000 | 147000 | 50000 | 3.416 | 43031.5 | 318.3 |
| x10_c1000 | 14700 | 1000 | 1.18 | 12461.7 | 145.2 |
| x100_entier | 147000 | 147000 | 3.108 | 47304.8 | 493.6 |
