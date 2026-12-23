"""Étape 5 · la préparation de la documentation, sans réseau : découpage, identifiants stables, sources."""
from nova import rag

PAGE = """# Retours sous 30 jours

*Mis à jour le 3 février 2026*

Introduction de la page.

## Le délai

Vous avez 30 jours après la livraison.

## L'état de l'article

### Non porté

Un article porté dehors est refusé.
"""


def test_un_passage_par_section_avec_sa_source():
    docs = rag.split_sections(PAGE, "retours/retour-30-jours.md")
    assert [d.metadata["heading"] for d in docs] == ["Retours sous 30 jours", "Le délai", "Non porté"]
    assert all(d.metadata["page"] == "retours/retour-30-jours.md" for d in docs)
    assert docs[1].page_content.startswith("Retours sous 30 jours · Le délai")      # le titre de la page garde le sens
    assert "Mis à jour" not in " ".join(d.page_content for d in docs)                # la date de mise à jour ne pollue pas la recherche


def test_identifiant_stable_et_change_si_le_passage_change():
    a, b = rag.split_sections(PAGE, "p.md"), rag.split_sections(PAGE, "p.md")
    assert [rag.passage_id(d) for d in a] == [rag.passage_id(d) for d in b]          # réingérer : aucun doublon
    c = rag.split_sections(PAGE.replace("30 jours après", "14 jours après"), "p.md")
    assert rag.passage_id(c[1]) != rag.passage_id(a[1])                              # passage modifié : remplacé


def test_toute_la_documentation_se_decoupe():
    docs = rag.load_passages()
    assert len(docs) > 300 and all(d.metadata["heading"] and d.page_content.strip() for d in docs)


def test_citation():
    d = rag.split_sections(PAGE, "retours/retour-30-jours.md")[1]
    assert rag.citation(d) == {"page": "retours/retour-30-jours.md", "title": "Retours sous 30 jours", "heading": "Le délai"}


class FakeStore:
    """Un faux stockage : il note ce qu'on y ajoute et ce qu'on en retire."""
    def __init__(self):
        self.added, self.deleted = [], []

    def add_documents(self, docs, ids):
        self.added += ids

    def delete(self, ids):
        self.deleted += ids


def test_indexation_rejouable_sans_doublon():
    passages = rag.split_sections("# Retours\n\n## Délai\n\n30 jours.\n\n## État\n\nNon porté.", "retours.md")
    store = FakeStore()
    assert rag.index_passages(store, passages, set()) == (2, 0)
    assert rag.index_passages(store, passages, set(store.added)) == (0, 0)          # relancée : rien n'est ajouté
    changed = rag.split_sections("# Retours\n\n## Délai\n\n14 jours.\n\n## État\n\nNon porté.", "retours.md")
    assert rag.index_passages(store, changed, set(store.added[:2])) == (1, 1)      # la règle change : nouvelle version, ancienne retirée
