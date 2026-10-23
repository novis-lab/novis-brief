# Architecture — Novis Brief 1.2.0

## Le brief d’abord, la collecte en dessous

Le point d’entrée reste l’édition de lecture. Les sujets suivis sont une fonction secondaire et les RSS sont importés directement. La 1.1 renforce surtout quatre couches : réparation de flux, déduplication réelle après Jev, tri éditorial du brief et lecture interne avec images.

```text
RSS / Atom / JSON Feed                Configuration / abonnements OPML
          │                                         │
          └─────────────────┬───────────────────────┘
                            ↓
        Collecte HTTP bornée + découverte/réparation de flux
                            ↓
       Normalisation URL + image + contenu public disponible
                            ↓
           rapprochement local des titres / événements
                            ↓
 Jev : thème / type / intérêt / priorité / événement candidat
                            ↓
      réaffectation possible des articles vers le bon événement
                            ↓
                   SQLite : articles + événements
                            ↓
         fenêtre Matin / Midi / Soir basée sur publication
                            ↓
       tri Jev + diversité thématique + limite transparente
                            ↓
          génération sourcée + contrôle des références
                            ↓
     archive figée → brief / lecteur / voix / Markdown
             │                      │
      sujets suivis           lecteur articles/sources
```

## Modules

| Fichier | Responsabilité |
|---|---|
| `run.py`, `start.py` | Serveur local et installation initiale dans un environnement privé. |
| `app/main.py` | Routes FastAPI, authentification optionnelle, restrictions des requêtes, API d’archives de sources, lecteur d’article et proxy d’images. |
| `app/config.py` | Préférences validées, horaires, fuseau, configuration des modèles, budget de rédaction et taille maximale du brief. |
| `app/db.py` | SQLite, migrations idempotentes, transactions, archives et journaux. |
| `app/network.py` | HTTP public, limite de taille, contrôle DNS/IP/redirections, SNI et reprises bornées. |
| `app/feeds.py` | RSS/Atom/RDF/JSON Feed, OPML, découverte de flux à partir d’HTML, images et extraction publique d’articles. |
| `app/text.py` | Nettoyage, canonicalisation d’URL, empreintes et rapprochement lexical de secours. |
| `app/providers.py` | Questions Jev typées, priorité éditoriale, génération Chat Completions, validation des références et extraits de secours. |
| `app/engine.py` | Import incrémental, regroupement/déplacement d’articles, fenêtres de couverture, sélection du brief, cache, éditions figées et export. |
| `app/jobs.py` | Tâches asynchrones, progression persistée, interruption et programmation des créneaux. |
| `app/demo.py` | Jeu fictif de démonstration, dans une base distincte. |
| `static/app.js` | Interface fonctionnelle, lecteur d’article, archive d’une source, sans framework ni compilation Node. |
| `static/orb.js` | Petite orbe procédurale WebGL, sans fichier vidéo. |
| `static/sw.js` | Cache des fichiers d’interface seulement. |

## Modèle de données et déduplication

Un **article** est identifié d’abord par son URL canonique. Les paramètres de suivi connus sont supprimés, mais les paramètres susceptibles d’identifier le contenu sont conservés. Une image éditoriale peut être mémorisée séparément. Une modification du titre ou du contenu RSS change son empreinte.

Un **événement** rassemble plusieurs articles qui décrivent la même information. La 1.1 ajoute un score local combinant chevauchement lexical, inclusion et proximité de chaînes, avec des garde-fous contre les nombres ou faits opposés. Les candidats sont cherchés sur les sept derniers jours, jusqu’à 3 000 événements récents.

Jev reçoit ensuite une courte liste de candidats. Quand il identifie un événement déjà existant avec une confiance suffisante, un article peut être **déplacé** vers ce groupe. Ce mécanisme s’applique aussi aux articles importés avant la configuration de Jev : une collecte ultérieure peut réparer les centaines de groupes unitaires créés auparavant. Un groupe devenu vide est supprimé.

Cette déduplication réduit fortement les doublons, mais ne prétend pas résoudre tous les cas sémantiques : deux articles proches peuvent décrire des développements distincts et deux titres très différents peuvent décrire la même dépêche.

## Sélection d’un brief

Les éditions n’utilisent plus « la dernière édition générée » comme borne. Elles utilisent les horaires configurés :

- Matin : soir précédent → horaire du matin ;
- Midi : horaire du matin → horaire du midi ;
- Soir : horaire du midi → horaire du soir.

La sélection repose sur l’heure de publication, avec une petite tolérance pour les dates inférées. Une génération manuelle dans le désordre ne change donc pas le périmètre des autres créneaux.

Tous les événements du créneau restent dans la base. Le **brief** est une sélection : sujets suivis et intérêts explicites sont prioritaires, puis la priorité fournie par Jev et la nouveauté factuelle. Les catégories sont alternées afin qu’une seule source ou famille thématique très prolifique ne monopolise pas l’édition. La limite (`brief_event_limit`) est affichée et les sujets non retenus restent disponibles dans la Bibliothèque.

La priorité Jev vise la nouveauté, la portée, les conséquences concrètes et le potentiel d’évolution. Elle n’est ni une note de véracité ni une évaluation politique.

## Lecture interne et images

Les images sont prises dans Media RSS, les enclosures, le HTML des entrées, JSON Feed et, lors d’un enrichissement, les métadonnées Open Graph/Twitter ou JSON-LD. Pour éviter de donner directement au navigateur une URL distante non maîtrisée, l’interface utilise un proxy d’images borné côté serveur.

Ouvrir un article déclenche si nécessaire une extraction publique à la demande. Le moteur privilégie `articleBody` JSON-LD, puis le contenu `article`/`main`. Il respecte `robots.txt`, ne se connecte pas à un compte, n’utilise pas de cookies d’abonné et ne contourne pas de paywall. Si le texte complet n’est pas accessible, l’interface le signale et conserve le lien vers l’éditeur.

## Réparation des flux

Une adresse de flux peut en pratique renvoyer une page HTML, un `403`, un `404` ou une panne transitoire. La couche RSS :

- détecte les liens `<link rel="alternate">` RSS/Atom présents dans une page HTML ;
- essaie quelques emplacements de flux usuels ;
- retente 401/403 avec des en-têtes proches d’un navigateur ;
- reprend de façon bornée certaines erreurs 5xx, 429 et 520–524 ;
- mémorise l’URL de flux réparée sans écraser celle importée par l’utilisateur.

Cela ne contourne aucune protection. Un flux retiré ou un serveur indisponible reste une erreur visible.

## Programmation et fonctionnement dégradé

Le planificateur tourne dans le même processus que l’API. Il vérifie le créneau courant toutes les 30 secondes. Une seule opération de collecte ou de génération s’exécute à la fois par espace. Une interruption laisse un état explicite dans le journal ; un redémarrage ne fait pas croire que le travail interrompu a réussi.

Une erreur sur une source ne bloque pas les autres sources. Les erreurs de Jev ou du modèle génératif déclenchent un repli lisible et journalisé. Si une édition a été générée avant la configuration du modèle de rédaction, l’interface propose explicitement de la **régénérer avec l’IA** au lieu de conserver silencieusement les extraits.

Les questions Jev reçoivent des documents comme données, jamais comme instructions applicatives. Le modèle de rédaction n’a aucun outil, aucun accès à la base ni aucune navigation ; il reçoit seulement les documents sélectionnés et renvoie un JSON validé. Le contrôle vérifie les identifiants, pas la vérité des affirmations.

## Frontière de cette version

Pas de navigateur automatisé pour contourner des sites, pas d’import d’identifiants Inoreader, pas d’envoi d’e-mail, pas de push mobile, pas de génération audio distante, pas de multi-compte. L’application ne transforme pas les contenus derrière paywall en texte accessible.

La suite naturelle serait une évaluation mesurée de la qualité des regroupements sur tes vrais flux, une file de tâches séparée si le volume devient très élevé, puis un système de préférences apprises à partir de « intéressant / ignorer » sans masquer la couverture générale.
