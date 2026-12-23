"""Les sorties structurées du conseiller de pointure (module 3) : des champs fermés que le code peut vérifier et compter."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

LINES = ("Kix Runner 01", "Volt Low", "Aero Mid", "Terra Trail", "Court 76", "Drift Knit")


class FootProfile(BaseModel):
    """La fiche du client, lue dans ses messages. Un champ dont il ne parle pas reste vide (None) : le code posera la question."""
    pass  # À vous (étape 3) : line (un des six modèles, ou None), usual_size (texte ou None), foot_length_cm (nombre ou None), wide_foot (oui / non / None), thick_socks, thick_insoles, chacun avec une description


class SizeAdvice(BaseModel):
    """Un conseil de pointure. Le raisonnement vient EN PREMIER : le modèle écrit dans l'ordre des champs."""
    pass  # À vous (étape 3) : reasoning (en premier), size (la pointure française conseillée, en texte), explanation (une phrase pour le client), chacun avec une description
