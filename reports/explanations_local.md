# Explications individuelles — ibm-hr-attrition, modèle v10

Seuil de refus : P(Yes) >= 0.838.

## refus_net — demande 478 : P(Yes) = 0.987 → REFUS

Principaux motifs défavorables :

- OverTime = Yes (+0.96)
- EnvironmentSatisfaction = 1 (+0.57)
- BusinessTravel = Travel_Frequently (+0.49)

Principaux éléments favorables :

- NumCompaniesWorked = 1 (-0.29)
- YearsSinceLastPromotion = 1 (-0.21)
- DistanceFromHome = 1 (-0.19)

Test contrefactuel (un seul attribut sensible modifié) : aucun.

![waterfall](shap_waterfall_refus_net.png)

## acceptation_nette — demande 1804 : P(Yes) = 0.027 → ACCORD

Principaux motifs défavorables :

- EnvironmentSatisfaction = 2 (+0.23)
- Gender = Male (+0.12) [attribut sensible]
- PercentSalaryHike = 14 (+0.08)

Principaux éléments favorables :

- BusinessTravel = Non-Travel (-0.68)
- JobSatisfaction = 4 (-0.49)
- OverTime = No (-0.41)

Test contrefactuel (un seul attribut sensible modifié) : aucun.

![waterfall](shap_waterfall_acceptation_nette.png)

## cas_limite — demande 1173 : P(Yes) = 0.835 → ACCORD

Principaux motifs défavorables :

- NumCompaniesWorked = 8 (+0.78)
- JobRole = Laboratory Technician (+0.70)
- MaritalStatus = Single (+0.34) [attribut sensible]

Principaux éléments favorables :

- EnvironmentSatisfaction = 4 (-0.44)
- OverTime = No (-0.41)
- PercentSalaryHike = 22 (-0.32)

Test contrefactuel (un seul attribut sensible modifié) : aucun.

![waterfall](shap_waterfall_cas_limite.png)

