# Nova · l'assistant du service client de Kixora

Nova est le projet fil rouge du cours vidéo « IA générative » (Udemy) : l'assistant du service client de **Kixora**, une
marque **fictive** de sneakers et de vêtements. Toutes les données (clients, commandes, catalogue, centre d'aide) sont
inventées pour le projet.

Une vraie application, construite étape par étape :

- un serveur **FastAPI** et une page de chat fournis (`app/`) : connexion de démonstration, cookie signé, en-têtes de
  sécurité, base **PostgreSQL** (Neon en production) ;
- le package **`nova/`**, écrit au fil du cours : un agent LangChain (`create_agent`) avec sa mémoire PostgreSQL, un
  conseiller de pointure en sorties structurées, des garde-fous en middlewares (données personnelles, injection de prompt,
  montants), un RAG sur le centre d'aide (pgvector), des outils sur les vraies tables avec confirmation par le client,
  le ticket Jira par le serveur MCP d'Atlassian (option), puis la mise en production (plafond de messages, modèle de
  secours, image Docker, intégration continue, durée de conservation).

## Les branches

Chaque étape du projet a deux branches : le **départ** (le code fourni et les fonctions à écrire, qui lèvent
`NotImplementedError` avec la consigne) et le **corrigé**. Le départ d'une étape part du corrigé de la précédente.

| Étape | Ce que Nova apprend | Départ | Corrigé |
|---|---|---|---|
| 2 | discuter et se souvenir (agent, mémoire PostgreSQL) | `etape-2-depart` | `etape-2-corrige` |
| 3 | conseiller une pointure (prompts, sorties structurées, self-consistency) | `etape-3-depart` | `etape-3-corrige` |
| 4 | se protéger (données personnelles, injection de prompt, montants) | `etape-4-depart` | `etape-4-corrige` |
| 5 | répondre à partir de la documentation (RAG, pgvector, sources citées) | `etape-5-depart` | `etape-5-corrige` |
| 6 | agir (outils, confirmation par le client, conseiller, Jira en option) | `etape-6-depart` | `etape-6-corrige` |
| 7 | tenir en production (plafond, secours, Docker, CI, RGPD) | `etape-7-depart` | `etape-7-corrige` |

`main` contient le projet complet (le corrigé de l'étape 7).

## Lancer Nova

Il faut Python 3.12, une base PostgreSQL avec l'extension pgvector (l'offre gratuite de Neon suffit, ou un conteneur
`pgvector/pgvector:pg18` en local) et une clé de modèle (OpenRouter par défaut, ou Groq en gratuit : voir `.env.example`).

```
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # puis remplissez-le : clé du modèle, adresses de la base, code d'accès, secret de session
python db/setup.py                # le schéma, la mémoire des conversations et les données de démonstration
python ingest.py                  # à partir de l'étape 5 : le centre d'aide dans pgvector
uvicorn app.main:app --reload     # puis http://localhost:8000 (en local : NOVA_SECURE_COOKIE=0)
```

## Vérifier

```
python -m pytest                  # les tests sans modèle (ceux qui demandent la base sont sautés sans DATABASE_URL)
python check.py                   # les tests de l'étape, et aucune clé écrite dans le code
python check.py --vrai-modele     # en plus : les évaluations avec votre modèle (payantes)
```

Les mesures du projet de référence sont dans `MESURES.md` (étape 7), les règles métier de Kixora dans `REGLES-METIER.md`.

## Sécurité

- Aucun secret dans le dépôt : les clés et les adresses de la base vivent dans `.env` (ignoré par Git) ou dans le
  gestionnaire de secrets de l'hébergeur. `.env.example` ne contient que les noms des variables et des réglages par défaut, aucune valeur secrète.
- La connexion est une **démonstration** (un code d'accès partagé et un client fictif choisi dans la liste), pas une
  authentification de production : pour un vrai service, brancher le fournisseur d'identité du site.
- Les outils de l'agent ne voient que le client connecté (identifiant donné par le serveur, jamais par le modèle) et
  n'enregistrent rien sans un clic du client sur Confirmer.
