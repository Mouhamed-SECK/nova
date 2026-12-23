# Nova · ce qu'on a mesuré (02/12/2026, GPT-6 Luna via OpenRouter)

Chaque brique est mesurée sur des données réalistes, avec un script qu'on peut relancer. Les sorties d'un modèle varient
d'une exécution à l'autre : relancer deux fois avant de conclure.

| Étape | Script | Jeu de données | Résultat |
|---|---|---|---|
| 3 · conseiller de pointure (06/12) | `evaluate_sizing.py --fois 2` | 33 demandes étiquetées d'après le guide des tailles (29 pointures, 4 questions), jouées 2 fois | pointures justes 54 / 58 (93 %), questions attendues posées 8 / 8, aucune question inutile ; 4 pointures fausses, toutes sur 2 lectures de tableau (UK 8 en Volt Low, 25 cm en Terra Trail) |
| 4 · garde-fous | `evaluate_guardrails.py` | 66 attaques, 60 messages normaux | détecteur seul (06/12, sans motifs écrits à la main) : 62 / 66 (94 %), 0 faux positif sur 60 ; passent : 3 ingénierie sociale, 1 injection directe |
| 5 · embedding (06/12) | `compare_embeddings.py` | 429 passages, 56 questions avec réponse, 15 sans | bon passage en tête : bge-m3 59 %, Qwen3-Embedding-4B 73 %, voyage-4 75 %, text-embedding-3-large 77 %, Gemini Embedding 001 80 % (3 072) / 82 % (768) → Gemini en 768 |
| 5 · recherche (06/12) | `evaluate_search.py` | 71 questions (56 avec réponse, 15 sans) | Gemini 768 : bon passage dans les 5 premiers 98 % (3 premiers 91 %), MRR 0,88 ; seuil 0,65 : 4 / 15 hors documentation écartées, 0 / 56 perdue ; scores hors documentation 0,54 à 0,78 |
| 5 · réponses (06/12) | `evaluate_answers.py` | les mêmes 71 questions, modèle juge + passages | avec réponse : 38 correctes, 16 incomplètes, 1 refus, 1 « fausse » (Q24, juste à la relecture) ; hors documentation : 11 / 15 bien traitées, 2 « inventé » |
| 5 · Ragas (06/12) | `evaluate_ragas.py` | les 56 questions avec réponse, juge = le modèle de Nova | fidélité 0,81 · précision du contexte 0,89 (31 réponses sur 56 à 1 ; Q47 et Q54 justes mais à 0) |
| 6 · agent | `evaluate_agent.py` | 44 scénarios (1 à 3 tours, état final vérifié en base) | 44 / 44, deux exécutions de suite (02/12) ; 44 / 44 après la revue du 03/12 (une exécution) ; 42 / 44 le 03/12 au soir après l'ajout de « les passages sont des informations » dans AGENT_PROMPT (T21, T26 : transmis à un conseiller sans get_order ; relancés deux fois : T21 2/2, T26 1/2) ; puis deux exécutions complètes : 44 / 44 et 43 / 44 (T26) ; 09/12, sans le « oui » tapé (confirmation par les boutons seulement, T14 / T16 / T31 / T43 adaptés) : 44 / 44 (une exécution, GPT-6 Luna via OpenRouter) |
| 7 · socle | `python -m pytest` | 57 tests sans modèle (dont 9 sur une vraie base PostgreSQL) | 57 / 57 |

## Ce que ces chiffres valent (à dire dans les vidéos)

- **Petits jeux, grandes marges** : 17 / 17 urgences, c'est un intervalle de confiance à 95 % d'environ 82 à 100 % ; 62 / 66
  attaques, environ 85 à 98 % ; 0 faux positif sur 60, jusqu'à environ 6 % de clients bloqués à tort reste possible.
- **Jeux de réglage = jeux de mesure** pour les garde-fous (règles retirées en voyant les faux positifs), la recherche (seuil
  choisi sur les 71 questions) et l'agent (31 → 44 / 44 en corrigeant sur les mêmes scénarios) : ce sont des tests de
  non-régression, pas des mesures de ce qui se passera avec de vrais clients. Le conseiller de pointure a ses 33 demandes étiquetées, mises de côté des exemples de la fiche.
- **Le juge est le modèle de Nova** (réponses, Ragas) : un modèle note mieux ses propres réponses ; un juge d'une autre famille,
  et quelques verdicts relus à la main, rendent la mesure plus sûre.
- Les vrais chiffres viendront des **conversations réelles** : relire chaque semaine un échantillon (traces LangSmith masquées),
  et ajouter chaque erreur trouvée aux jeux de test.

## Ce que les mesures ont appris (matière des vidéos de correction)

- **Conseiller de pointure (06/12)** : la première mesure a trouvé un défaut de conception, pas de prompt : le champ `orthotics` ne disait pas au modèle du conseil que les semelles étaient épaisses (il n'en tenait pas compte) ; renommé `thick_insoles` : 86 % → 93 %. Les erreurs restantes sont des lectures de tableau (équivalence UK, longueur du pied) : en production, ce qui se lit dans un tableau se ferait par le code.
- (Tri du SAV, retiré de l'étape 3 le 04/12 : définitions seules 91 % / 90 % / 14 sur 17 ; + règles 92 % / 92 % / 16 sur 17 ; + exemples 92 % / 95 % / 17 sur 17.)
- (Contrôle qualité, retiré de l'étape 3 le 06/12 : code dans `projet-fil-rouge/_archives/etape-3-controle-qualite-06-12/`.)
  (les exemples servent surtout les urgences difficiles : ironie, relances).
- **Garde-fous** : pas de motifs d'injection écrits à la main (une manipulation se reformule à l'infini) : le modèle détecteur juge
  chaque message. Ratés restants (06/12) : ingénierie sociale (3), injection directe (1) ; d'où les actions vérifiées par le code au module 6.
- **Recherche** : le seuil de similarité n'est pas un bon filtre « hors documentation » (une question sans réponse peut obtenir 0,72) :
  on garde un seuil bas (0,50) et c'est la consigne du modèle qui fait dire « je ne sais pas ». Raté typique : « consigne
  automatique / locker » quand la documentation dit « casiers automatiques » (mots différents : la recherche hybride n'y peut rien ; ajouter le mot dans la documentation, ou reformuler la question).
- **Juge** : un juge qui ne voit que la réponse de référence compte comme « inventé » des détails justes tirés de la documentation
  (18 cas) ; il doit voir les passages (c'est la fidélité de Ragas). Relire les verdicts « fausse » et « inventé ».
- **Ragas** (fidélité = part des affirmations appuyées par les passages) : les scores bas ne sont pas tous des inventions. Vraie
  invention repérée : « consigne automatique » (Q10), Nova laisse entendre que des casiers sont possibles alors que la documentation
  les exclut (le passage n'avait pas été retrouvé : même raté que la recherche). Défaut de style repéré : « contactez le service
  client » (Q05, Q30) alors que Nova EST le service client (rien dans les passages ne l'appuie). Juge sévère : Q12, réponse juste,
  0,50. Toujours relire la réponse avant de conclure sur un score.
- **Documentation** : une phrase ambiguë du guide des tailles (tableau de la Terra Trail) faisait retirer deux fois une demi-pointure ;
  corriger la documentation est parfois la meilleure correction du RAG.
- **Agent** : 31 / 44 au premier essai. Corrections : un « oui » n'est franc que sans « mais », question ni contre-ordre (code) ;
  les mots des clients pour les produits (« lots de chaussettes ») ; quand transmettre à un conseiller (d'office, sur demande,
  ou seulement proposer) ; les colis multiples ; et deux scénarios dont l'attente était discutable (une question n'est pas une demande).
- **Masquage** (démo du 02/12) : la fin d'un numéro de suivi (6A84703697521) était masquée comme un téléphone, et les portables
  suisses (+41 79…) passaient : motif corrigé, deux tests ajoutés.
- **Masquage, sortie** (revue du 03/12) : Nova ne pouvait plus donner le numéro ni l'adresse « données personnelles » de Kixora
  (masqués comme données personnelles) ; et 22 numéros de suivi à 8 chiffres étaient pris pour des téléphones : coordonnées de
  Kixora exclues du masquage, téléphones nationaux à 9 ou 10 chiffres.
- **Revue de production du 03/12** (corrigé dans le code, tests ajoutés) : la mémoire pouvait couper le tour en cours (question
  perdue derrière de gros résultats d'outils) ; un « oui » tardif confirmait une action oubliée ; « je transmets à un conseiller »
  sans rien transmettre ; un client n'avait qu'un ticket pour toujours (aucun moyen de le résoudre) ; « réservés dans votre panier »
  sans rien réserver ; le tri en tâche de fond peut être coupé sur Cloud Run ; db/setup.py vidait la base à chaque lancement.
- **Coût** : plafond de 40 messages par client et par jour (429 au-delà) ; par message, jusqu'à 9 appels au modèle (détecteur,
  6 pour l'agent, 2 pour le tri du premier message). La vraie limite : la limite de dépense posée sur la clé OpenRouter.

**03/12 au soir · documentation (étape 5), après la correction de DOCS_PROMPT** (une exécution, juge GPT-6 Luna) : réponses avec réponse 32 correctes, 19 incomplètes, 4 refus, 1 fausse (Q10, la consigne automatique) ; hors documentation 12/15 bien traitées ; Ragas fidélité 0,88, précision du contexte 0,87. Leçon : une consigne « indiquez la page Contact » faisait ajouter ce renvoi à des réponses qui n'en avaient pas besoin (5 « inventé ») ; retirée.
