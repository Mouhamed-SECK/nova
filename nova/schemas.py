"""Les sorties structurées du conseiller de pointure (module 3) : des champs fermés que le code peut vérifier et compter."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

LINES = ("Kix Runner 01", "Volt Low", "Aero Mid", "Terra Trail", "Court 76", "Drift Knit")


class FootProfile(BaseModel):
    """La fiche du client, lue dans ses messages. Un champ dont il ne parle pas reste vide (None) : le code posera la question."""
    line: Optional[Literal[LINES]] = Field(description="le modèle Kixora qui intéresse le client, s'il le nomme")
    usual_size: Optional[str] = Field(description="sa pointure habituelle, telle qu'il la donne : « 42 », « 42,5 », « UK 8 », « 42 ou 43 »")
    foot_length_cm: Optional[float] = Field(description="la longueur de son pied en centimètres, s'il l'a mesurée")
    wide_foot: Optional[bool] = Field(description="True : pied large ou cou-de-pied fort ; False : pied fin ou normal ; None s'il n'en dit rien")
    thick_socks: bool = Field(description="il portera la paire avec des chaussettes épaisses (randonnée, hiver)")
    thick_insoles: bool = Field(description="il porte des semelles orthopédiques épaisses")


class SizeAdvice(BaseModel):
    """Un conseil de pointure. Le raisonnement vient EN PREMIER : le modèle écrit dans l'ordre des champs."""
    reasoning: str = Field(description="le raisonnement, étape par étape : pointure de départ, chaussant du modèle, pied et chaussettes, pointure qui existe")
    size: str = Field(description="la pointure Kixora conseillée, en pointure française : « 42 » ou « 42,5 »")
    explanation: str = Field(description="pour le client, une phrase, en le vouvoyant : pourquoi cette pointure")
