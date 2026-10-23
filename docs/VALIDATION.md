# Validation de la livraison

Version 1.2.0 — 26 septembre 2026.

## Exécuté

**61 tests pytest réussis**, couvrant notamment :

- RSS, Atom, JSON Feed, OPML imbriqués, Media RSS, images d’enclosure et extraction d’images ; paramètres de suivi et dates.
- Détection d’une page HTML fournie à la place d’un flux, découverte de son RSS/Atom déclaré et récupération d’URL alternatives usuelles.
- HTTP borné, DNS épinglé, Host/SNI d’origine, redirections vers réseau privé refusées, limites de taille des réponses et des requêtes, reprises temporaires.
- Contrat Jev, réponses invalides, priorité de brief, références inventées ou empruntées à un autre événement, repli transparent.
- Import incrémental, déduplication d’URL, regroupement de titres proches entre plusieurs sources, déplacement d’articles après requalification Jev et suppression des groupes devenus orphelins.
- Fenêtres Matin/Midi/Soir stables indépendamment de l’ordre dans lequel les éditions sont générées.
- Nouvelles versions, archives figées, fuseau et changement d’heure.
- Lecture par révision, requalification après connexion tardive de Jev sans fausse nouveauté, isolation de la démonstration.
- API d’archive par source, aperçu léger des citations, lecteur interne d’article, migration des bases 1.0.x/1.1 vers 1.2 et conservation des colonnes image/flux réparé.
- Secrets non renvoyés, cookie d’accès, contrôle d’origine et JSON, progression des tâches, routes d’import/export et création/suppression du démarrage automatique macOS dans un répertoire de test isolé.

Compilation Python des modules et vérification syntaxique JavaScript effectuées.

**16 parcours d’interface vérifiés dans Chromium**, sans erreur JavaScript observée : les six pages principales, archive complète d’une source + ouverture dans le lecteur interne, aperçu d’une citation au survol, lecteur d’édition avec ses neuf événements fictifs, lecture et suivi persistés dans le serveur, recherche et ouverture de détail, les trois éditions, navigation mobile sans débordement et véritable espace initial vide.

Les captures du dossier `captures/` proviennent du code exécuté : ce ne sont pas des images générées à la place de l’application. Elles utilisent des textes fictifs clairement signalés.

## Méthode du contrôle navigateur

La politique du navigateur de cet environnement bloque les navigations HTTP. Le contrôle a donc employé `tests/browser_smoke.py --api-bridge` : les sources de l’interface sont chargées dans un document en mémoire, et ses appels `fetch` sont transmis par Python au véritable serveur FastAPI local. Les boutons, le rendu, la recherche, les états et les données persistantes restent exercés.

Cela **ne valide pas** la navigation HTTP native du navigateur, ses cookies en conditions réelles, son service worker, son installation PWA ou les restrictions réseau d’un appareil mobile. Les cookies et les en-têtes de sécurité ont été testés séparément avec le client de test HTTP FastAPI.

Le script permet aussi un contrôle HTTP normal sur votre machine :

```bash
# Terminal 1, après installation des dépendances de développement :
python run.py

# Terminal 2 :
python -m playwright install chromium
python tests/browser_smoke.py --url http://localhost:8877
```

Exécutez ce contrôle sur une instance de test dont l’espace réel est vide : ce cas fait partie des assertions du script. Il utilise l’espace fictif pour les changements lu/suivi.

## Non validé en conditions réelles

Aucune clé TypeSafe ou de rédaction de production n’a été fournie. Les tests de contrat IA utilisent des réponses simulées ; ils vérifient le code et ses replis, pas la qualité réelle d’un modèle ni l’accès de votre compte.

La sortie réseau du conteneur de développement ne permettait pas de valider vos flux réels. Les mécanismes de découverte/réparation sont testés localement ; un `403`, `404` ou `522` réel peut malgré tout rester insoluble si l’éditeur bloque les clients automatisés, a retiré son flux ou si son serveur/CDN est indisponible.

L’installation depuis PyPI sur un nouvel ordinateur, les lanceurs macOS/Windows, la construction Docker, les voix système, l’accès HTTPS distant et l’installation PWA n’ont pas été exécutés sur leurs plateformes respectives. Les scripts sont fournis, mais aucune compatibilité matérielle universelle n’est garantie.

Les tests ne constituent ni un audit de sécurité indépendant, ni une mesure de qualité éditoriale. Les premiers résumés réels doivent être relus en regard de leurs sources.
