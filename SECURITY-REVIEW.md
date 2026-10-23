# Sécurité et confidentialité

Audit local du 23 octobre 2026. Aucune clé réelle identifiée par le scan et la revue ciblée des alertes. Ce contrôle heuristique ne prouve pas l’absence de toute donnée sensible. Pas de fichier .env, base personnelle, cookies ou journal inclus. Les sources originales restent archivées séparément.

Aucune licence de redistribution n’a été trouvée dans l’archive. Dépôt privé ; aucune licence n’est inventée. Publication publique suspendue jusqu’à décision sur les droits et la licence.

Alertes examinées : compose.yaml référence une variable, sans valeur ; tests/test_app.py contient une URL avec identifiants fictifs sur example.com et une IP privée pour tester le refus SSRF. Ces cas sont conservés comme tests. Le prénom par défaut a été remplacé par Lecteur.
