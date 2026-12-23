"""Étape 5 · ranger le centre d'aide de Kixora dans PostgreSQL (pgvector) : python ingest.py [--recreer]
Rejouable : un passage inchangé garde son identifiant (rien n'est recalculé), un passage modifié est remplacé, un passage
supprimé de la doc est retiré. Adresse DIRECTE de la base (DATABASE_URL_DIRECT, sinon DATABASE_URL).
--recreer : la table est refaite (après un changement de modèle d'embedding : les vecteurs n'ont plus la même taille)."""
import sys

from nova import rag

if __name__ == "__main__":
    eng = rag.engine()
    try:
        eng.init_vectorstore_table(rag.TABLE, rag.vector_size(), overwrite_existing="--recreer" in sys.argv)
    except Exception as error:      # la table existe déjà : on la garde ; toute autre erreur (base injoignable, droits) s'affiche
        if "already exists" not in str(error):
            raise
    store = rag.vector_store(eng)
    passages = rag.load_passages()
    known = rag.known_ids(eng)
    added, removed = rag.index_passages(store, passages, known)
    print(f"{len(passages)} passages dans la documentation · {added} ajoutés · {removed} retirés · {len(passages) - added} inchangés.")
