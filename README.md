# Novis Brief

**Votre actualité, matin, midi et soir.**

Application personnelle exécutable, version **1.2.0**, livrée avec son code source. Elle collecte vos RSS, regroupe les événements et prépare des éditions de lecture. Le suivi de sujets est une fonction secondaire, accessible à part.

L’interface est une application Web responsive dans l’esprit Novis : blanc chaud, vert profond, cartes de lecture, titres éditoriaux et petite orbe WebGL. Aucun service externe de polices, aucune vidéo et aucun CDN JavaScript ne sont nécessaires à l’interface.

> L’espace réel est vide au premier démarrage. Le mode « Découverte » utilise une base séparée, avec des événements **entièrement fictifs et explicitement signalés**. Ce n’est pas un journal d’actualité prérempli.

## Démarrer

### Le plus simple

Installez **Python 3.11 ou plus récent**, décompressez l’archive, puis ouvrez le dossier `novis-brief`.

- Sur Mac : `lancer.command` ; si macOS demande une autorisation, utilisez le Terminal ci-dessous.
- Sous Windows : `lancer.bat`.
- Sous Linux : `bash lancer.sh`.

La commande commune, dans un terminal placé dans ce dossier, est :

```bash
python3 start.py
```

Sous Windows :

```powershell
py -3 start.py
```

Le lanceur crée `.venv`, installe les dépendances puis démarre le serveur et ouvre le navigateur. Une connexion Internet est nécessaire à cette première installation. Il n’installe ni extension de navigateur ni tâche de démarrage lors du premier lancement. Le démarrage automatique reste un choix explicite dans **Réglages → Téléphone / partout**.

Adresse de l’application : **http://localhost:8877**.

Gardez le terminal ouvert ; `Ctrl+C` arrête le serveur. Les données sont conservées dans `data/`.

Options : `python3 start.py --no-browser` pour ne pas ouvrir le navigateur, ou `--install-only` pour préparer l’environnement sans démarrer.

### Installation manuelle

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Sous Windows, l’activation s’effectue avec `.venv\Scripts\activate`.

## Première édition réelle

### 1. Connecter les modèles

Ouvrez **Réglages**. Deux fonctions sont volontairement séparées.

**Jev / TypeSafe** s’occupe du tri : thème, type éditorial, correspondance avec les centres d’intérêt saisis et rapprochement avec des événements candidats. Renseignez votre clé TypeSafe, conservez `jev-latest` ou indiquez un modèle autorisé sur votre compte, puis utilisez **Tester la connexion**.

**Rédaction** s’occupe des textes développés. Renseignez un fournisseur compatible avec l’API Chat Completions, sa clé et l’identifiant exact d’un modèle auquel votre compte donne accès. Aucun modèle payant n’est sélectionné à votre place. Utilisez ensuite **Tester la rédaction**.

Jev ne produit pas de prose : son API renvoie des décisions typées. Un modèle génératif distinct est donc nécessaire pour écrire les résumés complets. Références officielles :

- https://docs.typesafe.ai/introduction
- https://docs.typesafe.ai/introduction/quickstart
- https://docs.typesafe.ai/api
- https://docs.typesafe.ai/model-jaggedness/jev-1.13

Le sélecteur de fournisseur propose OpenAI, OpenRouter, Ollama et une URL personnalisée. Le transport implémenté est compatible avec `/chat/completions` et le mode JSON ; **la compatibilité de chaque modèle doit être vérifiée avec le bouton de test**. Le choix Ollama suppose qu’un serveur Ollama et un modèle compatible sont déjà installés : cette application ne les installe pas. Son URL locale habituelle est `http://127.0.0.1:11434/v1` ; la clé n’est pas nécessaire pour le serveur local sans authentification.

Les abonnements à une interface de chat ne sont pas utilisés : renseignez les accès API de votre fournisseur. Aucune clé n’est incluse dans l’archive.

### 2. Importer les sources

Dans **Sources → Importer**, déposez votre export OPML, ou collez vos URL RSS une par ligne. Les dossiers OPML sont conservés, les URL identiques sont ignorées, et les adresses refusées sont indiquées.

Formats acceptés : RSS, Atom, RDF et JSON Feed pour la collecte ; OPML, texte ou tableau JSON d’URL pour l’import de la liste d’abonnements. Limite d’import : 2 Mo / 500 sources par opération, 1 000 sources au total.

Si une adresse censée être un flux renvoie en réalité une page HTML, Novis Brief cherche désormais les balises RSS/Atom déclarées par le site puis quelques emplacements de flux usuels. Une adresse réparée est mémorisée séparément de l’adresse importée et signalée dans Sources. Les réponses 401/403 sont retentées avec des en-têtes de navigateur et les erreurs temporaires 5xx/522 font l’objet de reprises bornées. Cela améliore la récupération mais ne peut pas rendre disponible un serveur réellement hors ligne, ni contourner un accès protégé.

Inoreader n’est pas requis. Un export de ses abonnements peut servir de point de départ, mais il n’y a pas de synchronisation de ses états « lu » ou de ses favoris.

### 3. Préparer l’édition

Revenez dans **Mes éditions** et choisissez Matin, Midi ou Soir. **Actualiser** collecte et prépare une nouvelle version du créneau choisi. La progression apparaît dans un panneau sans recharger la page.

Avec la programmation active, le serveur prépare les créneaux de la journée pendant qu’il fonctionne. Par défaut : **07:30, 12:30 et 19:00, Europe/Paris**. Modifiez ces horaires dans Réglages.

Les trois éditions utilisent des **fenêtres fixes basées sur les horaires configurés et l’heure de publication des articles** : le matin couvre le créneau depuis l’édition du soir précédente, le midi couvre le matin → midi et le soir couvre midi → soir. Générer les éditions dans le désordre ne change donc plus leur période. La période exacte s’affiche toujours. Une régénération du même créneau crée une nouvelle version sans écraser l’archive.

Si le serveur était éteint, il prépare le créneau courant à son redémarrage ; il ne prétend pas avoir publié les créneaux manqués. Avant le premier créneau du matin, il attend celui-ci. Une édition préparée après une collecte en erreur le signale. Un résultat vide n’est pas une preuve qu’aucun événement ne s’est produit dans le monde.

## Ce que vous pouvez utiliser

**Lire l’édition complète** ouvre une lecture continue : vue d’ensemble lorsque le modèle la produit, résumé développé de chaque événement, contexte documenté, limites et liens vers les articles. Les cartes de la page d’accueil ne sont qu’une entrée rapide vers cette lecture.

**Ouvrir un événement** affiche ses sources, les paragraphes et les références. Sur ordinateur, **survoler une référence numérotée affiche immédiatement un aperçu de l’article cité** (média, titre, date, image et extrait) sans lancer d’extraction distante ; un clic ouvre ensuite la source. Chaque source s’ouvre dans un **lecteur intégré** : l’application tente d’afficher le texte public de l’article et son image, tout en gardant un bouton vers le site d’origine. Elle ne contourne ni paywall ni restriction d’accès. **Suivre** conserve l’événement dans vos suivis. **Marquer comme lu** enregistre la version connue : une modification de son contenu le rend de nouveau non lu.

**Sujets suivis** permet aussi de créer une veille par expressions explicites. Dans cette version, ces sujets utilisent une correspondance de mots-clés, pas une recherche sémantique illimitée. Un sujet trop large peut donc inclure des articles hors contexte ; des expressions précises donnent de meilleurs résultats.

**Sources** permet maintenant d’ouvrir une source et de parcourir tous ses articles archivés directement dans Novis Brief, avec image lorsqu’elle est disponible. **Bibliothèque** conserve tous les événements collectés — y compris ceux que Jev n’a pas retenus pour le brief — et permet de les chercher ou de filtrer par thème. **Historique** donne accès aux éditions archivées. La suppression d’un abonnement n’efface pas les articles déjà collectés.

**Écouter** utilise la synthèse vocale du navigateur, avec pause et arrêt. Les voix et leur fonctionnement local ou distant dépendent de votre navigateur et de votre système. Ce n’est pas un service de podcast généré à distance par l’application.

**Exporter** produit un fichier Markdown de l’édition, avec les liens sources. Vous pouvez également exporter la liste des abonnements en OPML.


### Téléphone et démarrage automatique

La version 1.2 ajoute une navigation mobile fixe en bas de l’écran et une installation PWA plus directe. Depuis **Réglages → Téléphone / partout**, Novis Brief indique si l’application peut être installée par le navigateur. Sur iPhone/iPad, utilisez Safari → Partager → **Sur l’écran d’accueil**. Sur Android/Chrome, le bouton d’installation apparaît lorsque le navigateur rend l’installation disponible.

Le même panneau permet d’activer **Démarrage automatique**. Cette action crée uniquement une configuration pour le compte utilisateur courant : LaunchAgent sous macOS, entrée de démarrage sous Windows, ou service utilisateur systemd / autostart XDG sous Linux. Le serveur est alors lancé en arrière-plan avec `--no-browser`, ce qui permet au planificateur matin/midi/soir de fonctionner après ouverture de session. Désactiver le bouton retire cette configuration. Si le dossier de Novis Brief est déplacé, désactivez puis réactivez le démarrage automatique depuis le nouvel emplacement.

Pour utiliser Novis Brief sur un téléphone, l’URL doit être réellement joignable depuis ce téléphone. Le mode par défaut `127.0.0.1` reste volontairement local à l’ordinateur. Pour un accès réseau ou distant, utilisez une clé `NOVIS_ACCESS_TOKEN` longue, `NOVIS_TRUSTED_HOSTS` et de préférence un reverse proxy HTTPS.

## Ce que les modes signifient

| Mode affiché | Fonctionnement |
|---|---|
| Démonstration | Textes fictifs préparés pour explorer l’interface ; aucun appel RSS ou IA externe depuis cet espace. |
| Extraits | Collecte et lecture fonctionnelles, mais aucune rédaction générative ; le texte n’est pas présenté comme un résumé complet IA. |
| Mixte | Certaines synthèses ont été rédigées, d’autres restent des extraits à cause d’un budget, d’un échec ou d’une réponse invalide. |
| Synthèse sourcée | Paragraphes générés avec des identifiants de sources valides ; leur exactitude sémantique reste à vérifier au besoin. |

Les états « clé configurée », « test réussi » et « article réellement analysé par Jev » ne sont pas confondus. Sans Jev, des règles locales assurent un classement de secours, explicitement indiqué. Les articles récemment importés avant la connexion de Jev sont requalifiés lors d’une collecte ultérieure, dans la limite du budget, sans créer de fausses nouveautés. À partir de la 1.1, cette requalification peut aussi **déplacer un article vers l’événement correspondant identifié par Jev** et supprimer le groupe orphelin : la connexion tardive de Jev corrige donc réellement les regroupements au lieu de seulement changer les étiquettes.

## Couverture, qualité et coûts

Un RSS ne donne pas toujours le texte intégral. L’application identifie les extraits et n’invente pas le contenu manquant. Lorsqu’un article est ouvert dans le lecteur intégré, Novis Brief peut tenter à la demande d’extraire le texte public et l’image éditoriale (RSS Media, enclosure, HTML, Open Graph/Twitter ou JSON-LD). L’extraction consulte `robots.txt`, reste bornée et ne contourne pas les abonnements ni les paywalls. L’enrichissement automatique lors des collectes reste configurable.

Les identifiants cités par le modèle sont contrôlés : une référence inventée ou issue d’un autre événement est rejetée. **Ce contrôle ne démontre pas que chaque phrase est fidèle à son document.** Les regroupements sont prudents, mais peuvent encore fusionner ou séparer des événements de manière imparfaite. Plusieurs sites peuvent reprendre la même dépêche ; le nombre de sites n’est pas un nombre de confirmations indépendantes.

Les instructions de rédaction imposent la distinction entre faits rapportés, déclarations, analyses et opinions. Elles demandent de ne pas déduire les opinions politiques du lecteur et de ne pas recommander de choix politiques. Ce sont des garde-fous, pas une garantie absolue contre les erreurs des modèles.

Limites initiales, configurables lorsque précisé :

- Collecte : cinq sources en parallèle, jusqu’à 500 entrées par réponse et 5 Mo par flux ; ancienneté initiale de trois jours, configurable de 1 à 30 jours.
- Jev : jusqu’à 500 articles par collecte par défaut ; classification sur titre et extrait. Jev produit aussi une priorité éditoriale de brief fondée sur la nouveauté, la portée, les conséquences concrètes et le potentiel d’évolution. Ce score n’est **ni une note de véracité, ni une recommandation politique**.
- Brief : jusqu’à 60 événements retenus par édition par défaut (`brief_event_limit`, configurable de 10 à 200). Les autres restent consultables dans la Bibliothèque ; l’interface affiche combien ont été considérés et combien ont été retenus. Les contenus promotionnels ne sont pas mis dans le brief sauf s’ils sont suivis.
- Rédaction : jusqu’à 100 nouvelles synthèses d’événements par édition par défaut, réutilisation des synthèses inchangées en cache. Les anciens réglages enregistrés conservent leur valeur jusqu’à modification. Quatre documents provenant de sites distincts au maximum sont transmis par événement, 7 000 caractères par document ; les autres liens restent disponibles.
- Enrichissement public : 30 tentatives automatiques par collecte, plus un enrichissement à la demande lors de l’ouverture d’un article.

Le tri du brief est volontairement distinct de la conservation : un sujet non retenu n’est pas supprimé. Le moteur alterne les catégories pour éviter qu’un flux très prolifique monopolise toute l’édition. Le regroupement réduit les répétitions en combinant URL canonique, proximité de titre et décision Jev, sans promettre une déduplication parfaite. Les facturations éventuelles sont celles de vos fournisseurs ; aucun montant ou gain de temps n’est garanti.

## Données et accès

La base personnelle se trouve dans `data/brief.sqlite3`. La démonstration utilise `data/demo.sqlite3`. Les clés saisies dans Réglages sont enregistrées dans `data/secrets.json`, jamais dans le stockage local du navigateur ni dans les réponses de lecture des paramètres. **Ce fichier est en clair sur le disque** : droits 600 sur les systèmes Unix, protection à compléter avec les permissions du compte sous Windows.

Le fichier `.env.example` permet une configuration par variables d’environnement. Copiez-le vers `.env` si nécessaire. Les valeurs non vides définies dans `.env` sont prioritaires sur l’interface. N’envoyez jamais `.env`, `secrets.json` ou `data/` dans un dépôt public.

Pour une sauvegarde simple, arrêtez le serveur, puis copiez tout le dossier `data/` vers un emplacement protégé. Sauvegarder seulement le fichier SQLite pendant une écriture peut oublier le journal WAL. Pour déplacer l’application, transférez son code et ses données, mais recréez `.venv` sur le nouvel ordinateur.

Par défaut, le serveur écoute seulement cet ordinateur. Pour le consulter depuis un téléphone, il faut un serveur accessible au téléphone, une clé `NOVIS_ACCESS_TOKEN` d’au moins 24 caractères et une liste explicite `NOVIS_TRUSTED_HOSTS`. Ajoutez un reverse proxy HTTPS pour un usage réseau ou distant ; ne publiez pas directement un port sans protection. Ce n’est pas une application multi-utilisateur.

Une PWA, un service worker et une navigation mobile dédiée sont inclus pour l’installation de l’interface lorsque le navigateur l’autorise. Seuls les fichiers de l’interface sont mis en cache : **les articles privés ne sont pas disponibles hors connexion dans cette version**. Un serveur local sur un ordinateur n’est pas automatiquement accessible sur mobile. HTTPS est à prévoir pour l’installation PWA sur un serveur distant.

Le connecteur réseau refuse les sources sur des adresses privées, vérifie les redirections et fixe l’IP publique validée tout en conservant Host et SNI. Le serveur traite les textes collectés comme non fiables et les affiche sans injecter leur HTML. Ces protections ne remplacent pas un audit de sécurité avant ouverture à d’autres personnes.

## Option Docker

Des fichiers `Dockerfile` et `compose.yaml` sont fournis. Ils ne sont pas nécessaires pour démarrer avec Python. La construction Docker n’a pas été exécutée dans l’environnement de livraison.

Définissez une clé longue `NOVIS_ACCESS_TOKEN` dans `.env`, puis :

```bash
docker compose up --build -d
```

Le port est publié sur `127.0.0.1:8877` et les données dans un volume nommé. Les clés IA se renseignent ensuite dans l’interface. Un reverse proxy et une configuration de domaine sont nécessaires pour un accès distant. Gardez **un seul processus / une seule réplique** : le planificateur interne n’est pas prévu pour plusieurs workers concurrents.

## Validation et développement

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

La livraison comprend **61 tests automatisés réussis**, ainsi qu’un contrôle de 16 parcours d’interface dans Chromium, dont l’aperçu des sources au survol et la navigation mobile. Détails et limites dans `docs/VALIDATION.md`.

Les appels vers les fournisseurs IA sont testés avec des réponses simulées respectant leur contrat, **pas avec des clés de production**. Les connexions RSS externes n’ont pas pu être validées depuis l’environnement de réalisation. Après l’installation, utilisez les boutons de test et vérifiez une première édition avec vos propres flux.

Arborescence et choix techniques : `docs/ARCHITECTURE.md`.

## Validation Publisher — 23 octobre 2026

61 tests Python exécutés avec succès. Captures réelles locales dans docs/captures. Les anciens bilans de livraison décrivent la validation d’origine ; le bilan courant est docs/VALIDATION-PUBLISHER.md.

Code conservé privé en l’absence de licence explicite. Voir SECURITY-REVIEW.md et SECURITY.md.
