# Novis Brief 1.2.0

## Références plus rapides à vérifier

- Sur ordinateur, le survol d’une citation numérotée ouvre une carte d’aperçu avec média, date, titre, image et extrait de l’article concerné.
- Le survol utilise un nouvel endpoint de prévisualisation **léger** : il lit uniquement les données déjà collectées et ne déclenche pas l’extraction complète de la page distante.
- Le clic conserve le comportement existant et ouvre le lecteur intégré complet.
- Les nouvelles éditions embarquent également un extrait de chaque source afin d’afficher les aperçus sans requête supplémentaire lorsqu’il est disponible.

## Téléphone / PWA

- Navigation mobile persistante en bas de l’écran : Brief, Suivis, Bibliothèque, Sources et Réglages.
- Zones tactiles agrandies pour les citations et actions importantes.
- Manifest PWA enrichi : raccourcis Brief / Suivis / Sources et meilleure intégration en mode standalone.
- Réglages dédiés avec indication d’installation PWA et instructions iPhone/iPad lorsque l’installation programmée n’est pas disponible.
- Le lecteur d’article et les panneaux restent plein écran sur petits écrans.

## Démarrage automatique

- Nouveau contrôle **Réglages → Téléphone / partout → Démarrage automatique**.
- macOS : LaunchAgent utilisateur.
- Windows : entrée de démarrage du compte utilisateur.
- Linux : service systemd utilisateur avec repli XDG Autostart lorsque systemd utilisateur n’est pas disponible.
- L’application démarre avec `--no-browser`, donc le serveur et le planificateur fonctionnent sans ouvrir une fenêtre à chaque connexion.
- Le contrôle peut être désactivé depuis la même interface.

## Validation

- 61 tests Python réussis.
- 16 parcours d’interface Chromium via le pont API de validation.
- Aucun JavaScript error détecté pendant le smoke test.
- Le parcours vérifie notamment l’archive d’une source, le lecteur intégré, l’aperçu au survol, les trois éditions et la navigation mobile.
