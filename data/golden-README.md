# Jeu d'évaluation du RAG de Nova (`golden.json`)

71 questions de clients, construites à la main à partir des 35 pages du centre d'aide (`docs-kixora/docs/`, version du 16/02/2026),
sans modifier les pages.

## Format

Chaque élément : `id`, `question`, `answerable`, `sources` (liste de `{page, heading}`), `answer` (réponse de référence, 1 ou 2
phrases, tirée des docs uniquement), `difficulty` (`facile`, `moyen`, `difficile`), `type`. Deux champs en plus :

- `evidence` : pour chaque source, l'extrait exact du passage qui porte la réponse (preuve vérifiable) ;
- `also_in` : d'autres passages qui contiennent aussi la réponse (souvent la FAQ ou une page voisine). Un retriever qui les remonte
  n'a pas tort : à compter comme un succès si l'on veut une mesure indulgente.

Un passage = une section : le titre H3 quand il y en a, sinon le H2. Le texte d'un H2 placé avant son premier H3 est identifié
par le titre du H2 (un seul cas, dans `also_in` de Q53). `heading` = le texte du titre, sans les `#`, copié de la page.

## Construction

1. Lecture de toutes les pages ; questions écrites comme les clients écrivent (familier, paraphrases, « pompes », « colis »,
   « remboursé quand »), jamais en recopiant un titre.
2. Répartition calée sur le volume réel du SAV : livraison et retours en tête, puis commande, paiement, produits, compte, droits.
3. Cas difficiles volontaires : réponse dans un tableau (guides des tailles, tarifs à l'étranger, ce qui est remboursé), exceptions
   (vente finale, broderie, chaussettes, douane suisse, drops), questions à deux passages, calculs (délais, montants, seuils),
   pièges qui ressemblent à une page mais dont la réponse est ailleurs.
4. Questions sans réponse : elles ont l'air du domaine mais les docs ne disent rien (vérifié par recherche dans toutes les pages).
   Réponse attendue : Nova le dit sans inventer. La boutique physique n'en fait PAS partie : les docs disent qu'il n'y en a pas (Q31,
   type « prémisse fausse »).
5. Vérification automatique par script au moment de la construction : chaque titre existe exactement dans sa page et
   chaque `evidence` se trouve mot pour mot dans le passage cité. Toutes les réponses ont été relues contre le texte.

## Comptes

- 56 répondables, 15 sans réponse (11 du domaine, dont 1 produit inexistant et 1 qui demande les données d'une commande ; 4 hors sujet).
- 7 questions à deux sources.

| Type | Nombre |
|---|---|
| exception | 12 |
| numérique | 10 |
| simple | 10 |
| piège | 9 |
| tableau | 8 |
| multi-passages | 6 |
| prémisse fausse | 1 |
| hors documentation | 9 |
| produit inexistant | 1 |
| données de commande | 1 |
| hors sujet | 4 |

| Difficulté | Répondables | Sans réponse | Total |
|---|---|---|---|
| facile | 13 | 4 | 17 |
| moyen | 25 | 5 | 30 |
| difficile | 18 | 6 | 24 |

Rubriques des sources (passages cités) : livraison 14, retours 13, commander 9, paiement 8, produits 8, légal 5, compte 3, aide 2,
accueil 1.
