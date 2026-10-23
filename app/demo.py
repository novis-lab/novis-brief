"""Explicit, isolated illustrative data. Never imported into the user's news DB."""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from .engine import snapshot_event, SLOTS
from .text import sid

STORIES = [
 ('tech','Un modèle ouvert mise sur les tâches longues, plutôt que sur la conversation',
  'Un laboratoire fictif présente un modèle destiné à enchaîner plusieurs étapes dans un même travail : lire des documents, préparer un résultat et vérifier sa cohérence. L’annonce met l’accent sur la continuité de la tâche, plus que sur la rapidité d’une réponse isolée.',
  'Le point à examiner n’est pas seulement la démonstration. La disponibilité des poids, les conditions d’utilisation et les évaluations reproductibles permettraient de distinguer une promesse d’un outil réellement utilisable. Cet exemple illustre la façon dont Novis sépare une annonce de ses éléments vérifiables.'),
 ('planete','Les données de l’océan deviennent plus faciles à explorer',
  'Dans cet exemple fictif, une équipe de recherche rassemble des mesures de température et de salinité dans un catalogue commun. L’objectif annoncé est de permettre à d’autres équipes de comparer leurs observations sans reconstruire chaque jeu de données.',
  'Une meilleure accessibilité des données ne signifie pas que toutes les séries sont directement comparables. La profondeur des mesures, les instruments et la période observée restent indispensables à l’interprétation. Le brief conserve ces limites plutôt que de réduire le sujet à un chiffre spectaculaire.'),
 ('economie','Des entreprises testent une semaine de réunions allégée',
  'Un collectif fictif expérimente deux demi-journées sans réunions récurrentes. Les équipes conservent les échanges nécessaires aux opérations, mais regroupent les points de coordination dans des créneaux définis.',
  'Le test vise à observer le temps disponible pour les tâches de fond et non à prouver une hausse générale de productivité. Dans un vrai article, Novis préciserait le nombre d’équipes, la durée de l’essai et les indicateurs réellement mesurés.'),
 ('science','Une batterie expérimentale franchit une nouvelle étape de test',
  'Un prototype fictif est soumis à une série de cycles de charge en laboratoire. L’équipe présente les conditions d’essai et annonce vouloir publier les résultats détaillés avant de parler d’une utilisation industrielle.',
  'Un résultat de laboratoire ne suffit pas à démontrer la durée de vie dans un véhicule ou un réseau électrique. Les conditions de température, les coûts et le passage à l’échelle restent des questions distinctes. Cette démonstration montre comment les réserves restent visibles dans le résumé.'),
 ('culture','Une exposition explore nos premières interfaces numériques',
  'Un musée fictif rassemble des ordinateurs, des logiciels et des témoignages autour de l’histoire des interfaces. Le parcours s’intéresse à la façon dont les gestes du quotidien se sont transformés avec l’arrivée de la souris, du web et des écrans tactiles.',
  'Le sujet offre une respiration culturelle dans une édition généraliste. Dans la version alimentée par tes flux, les informations pratiques et les dates seraient reprises des sources, sans être complétées de mémoire.'),
 ('societe','Des bibliothèques expérimentent de nouveaux espaces de travail',
  'Plusieurs bibliothèques fictives réorganisent leurs salles pour distinguer le travail silencieux, les petits groupes et l’accompagnement numérique. Le projet prévoit de recueillir les retours des lecteurs avant de pérenniser les aménagements.',
  'Le suivi d’un sujet permettrait de retrouver ensuite le bilan de cette expérimentation, plutôt que de revoir son annonce à chaque édition. Les nouveaux articles resteraient reliés au sujet que tu as choisi de suivre.'),
 ('tech','Un outil de développement rend ses erreurs plus explicites',
  'Une équipe fictive de développement ajoute des messages d’erreur contextualisés à son outil. Les informations techniques restent disponibles, avec une explication de l’étape qui a échoué et des paramètres à vérifier.',
  'Cet exemple illustre la veille technique : une évolution peut être utile sans devenir une actualité centrale pour tout le monde. Le tri peut la relier à tes thèmes explicites, tout en conservant les autres rubriques du journal.'),
 ('sport','Une course locale ouvre un parcours accessible aux débutants',
  'Les organisateurs fictifs d’une course présentent un format plus court, séparé du parcours principal. Ils souhaitent accueillir les participants qui découvrent l’événement sans modifier les conditions de la course longue.',
  'Dans une édition réelle, les distances, les conditions d’inscription et les horaires devraient être confirmés par l’organisateur. Ici, aucun lieu ni rendez-vous réel n’est annoncé.'),
 ('science','Un atlas du ciel ajoute une nouvelle couche de données',
  'Une équipe fictive publie une mise à jour de son atlas astronomique. Les données sont accompagnées de descriptions des instruments et d’une documentation destinée à faciliter leur réutilisation.',
  'Le nombre d’objets recensés et leur nature doivent être distingués. Ajouter un catalogue ne signifie pas nécessairement avoir découvert de nouveaux objets. Novis conserve cette nuance dans le texte développé.')
]

def seed_demo(db):
    now=time.time(); day=datetime.fromtimestamp(now,ZoneInfo('Europe/Paris')).date().isoformat()
    marker=db.one("SELECT value FROM settings WHERE key='demo_day'")
    if marker and json.loads(marker['value'])==day: return
    with db.connect() as c:
        for table in ['event_reads','articles','events','feeds','topics','editions','summary_cache']:
            c.execute(f'DELETE FROM {table}')
    stories=[]
    for i,(category,title,p1,p2) in enumerate(STORIES):
        eid=f'demo-event-{i+1}'
        db.execute('INSERT INTO events(id,title,category,created_at,last_change,followed) VALUES(?,?,?,?,?,?)',
                   (eid,title,category,now-18000+i*180,now-900+i*40,int(i==1)))
        for k in range(2):
            feed_id=f'demo-feed-{k+1}'
            db.execute('INSERT OR IGNORE INTO feeds(id,url,title,category,status,last_success,created_at,item_count) VALUES(?,?,?,?,?,?,?,?)',
                       (feed_id,f'https://exemple-{k+1}.invalid/feed','Source illustrative '+str(k+1),'general','demo',now,now,9))
            aid=f'demo-article-{i+1}-{k+1}'
            txt=p1 if not k else p2
            db.execute('''INSERT INTO articles(id,feed_id,url,title,summary,content,content_origin,publisher,domain,published_at,
                        ingested_at,changed_at,content_hash,event_id,category,kind,analysis) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (aid,feed_id,f'https://exemple-{k+1}.invalid/article/{i+1}',title,txt,txt,'demo',
                        'Source illustrative '+str(k+1),f'exemple-{k+1}.invalid',now-18000+i*600,
                        now-1200,now-900+i*40,sid(txt),eid,category,'fait',json.dumps({'provider':'demo'})))
        e=snapshot_event(db,eid,now-86400,now)
        sources=[{key:a[key] for key in ['id','url','title','publisher','domain','published_at','content_origin','kind','date_inferred']} for a in e['articles']]
        refs=[s['id'] for s in sources]
        e['sources']=sources; del e['articles']
        e['summary']={'title':title,'paragraphs':[{'text':p1,'source_ids':[refs[0]]},{'text':p2,'source_ids':[refs[1]]}],
                      'key_points':[{'text':p1.split('. ')[0]+'.','source_ids':[refs[0]]}],
                      'context':[],'uncertainties':['Exemple fictif destiné à tester la lecture ; aucune actualité réelle n’est rapportée.'],
                      'mode':'demo','model':None}
        e['analysis_mode']='demo'; e['featured']=i<3; e['has_excerpt_only']=False
        stories.append(e)
    for slot in SLOTS:
        # A browsable sample of each edition, explicitly not a report of real news.
        selected=stories if slot!='noon' else stories[3:]
        payload={'id':'demo-'+slot,'version':1,'day':day,'slot':slot,'slot_label':SLOTS[slot],
                 'cutoff_start':now-86400,'cutoff_end':now,'created_at':now,'events':selected,'recap':[],
                 'overview':[
                   {'text':'Prenons un peu de recul. Cette édition de démonstration relie les évolutions des outils numériques, le partage des connaissances scientifiques et leurs usages au quotidien. Les textes sont fictifs : ils servent à explorer l’application avant d’importer tes propres sources.',
                    'event_ids':[selected[0]['id']]},
                   {'text':'Au-delà des annonces, le fil conducteur est la vérification : qu’est-ce qui est réellement disponible, comment les résultats ont-ils été obtenus et que reste-t-il à confirmer ? Chaque synthèse conserve ses références et ses limites. Tu peux lire l’ensemble, ouvrir un sujet ou le suivre dans le temps.',
                    'event_ids':[e['id'] for e in selected[:3]]}],
                 'mode':'demo','demo':True,'warnings':[],
                 'stats':{'articles':len(selected)*2,'events':len(selected),'publishers':2,'grouped_articles':len(selected),
                          'reading_minutes':8 if slot!='noon' else 5,'jev_articles':0,'generative_events':0,
                          'excerpt_only_events':0,'source_errors':0}}
        db.execute('INSERT INTO editions(id,day,slot,cutoff_start,cutoff_end,created_at,payload) VALUES(?,?,?,?,?,?,?)',
                   (payload['id'],day,slot,now-86400,now,now,json.dumps(payload,ensure_ascii=False)))
    db.execute('INSERT INTO topics(id,title,keywords,created_at,last_seen) VALUES(?,?,?,?,?)',
               ('demo-topic-tech','Intelligence artificielle',json.dumps(['modèle','intelligence artificielle']),now-90000,now-5000))
    db.execute('INSERT INTO topics(id,title,keywords,created_at,last_seen) VALUES(?,?,?,?,?)',
               ('demo-topic-science','Science ouverte',json.dumps(['données','chercheurs','atlas']),now-90000,now-5000))
    db.setting('demo_day',day)
