# Novis Brief 1.1.0 — correctifs du 26 septembre 2026

Cette version répond aux problèmes observés sur la première collecte réelle.

## Corrections principales

- **Matin/Midi/Soir stables** : un brief généré dans le désordre ne prend plus le dernier brief comme point de départ. Chaque créneau possède sa propre fenêtre fondée sur les horaires configurés.
- **Déduplication Jev réellement appliquée** : la requalification d’un ancien article peut maintenant le déplacer vers l’événement déjà identifié par Jev ; les groupes unitaires orphelins sont supprimés.
- **Déduplication locale renforcée** : rapprochement de titres proches provenant de plusieurs flux, y compris au sein d’un même lot de synchronisation.
- **Tri Jev du brief** : priorité éditoriale + diversité des catégories + nombre maximal de sujets configurable. Rien n’est perdu : le reste reste dans Bibliothèque.
- **Régénération IA visible** : lorsqu’une édition a été créée en mode Extraits/Mixte, un bouton permet de relancer sa rédaction après configuration du modèle.

## Sources et articles

- archive complète de chaque source consultable depuis l’application ;
- lecteur interne de chaque article avec lien vers l’éditeur ;
- récupération du texte public à la demande quand c’est possible ;
- images depuis Media RSS, enclosure, HTML, JSON Feed, Open Graph/Twitter et JSON-LD ;
- proxy d’images borné côté serveur ;
- découverte automatique d’un vrai flux quand l’adresse importée renvoie une page HTML ;
- reprises bornées pour certains 403/429/5xx/522 et mémorisation d’une URL de flux réparée.

## Migration

La base 1.0.x est migrée automatiquement. Les nouvelles colonnes `feeds.resolved_url` et `articles.image_url` sont ajoutées sans effacer tes données.

## Validation

- 59 tests pytest réussis ;
- 15 parcours Chromium réussis via le pont API de l’environnement ;
- aucune erreur JavaScript observée pendant ce contrôle.
