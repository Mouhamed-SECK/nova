"""Étape 4 · les garde-fous de Nova, en middlewares de l'agent (module 4 ; OWASP Top 10 des applications LLM) :
1. masquer les données personnelles AVANT qu'elles partent au modèle et soient enregistrées (middleware officiel PIIMiddleware) ;
2. repérer les manipulations (injection de prompt) : le modèle juge chaque message ; si c'en est une, Nova refuse ;
3. confier à un conseiller les demandes d'argent au-delà de 300 € (décision du métier, écrite dans le code) ;
4. relire la réponse avant qu'elle parte : aucune donnée personnelle, aucun lien inventé.
"""
import logging
import re
from typing import Optional

from langchain.agents.middleware import PIIMiddleware, after_model, before_model, hook_config
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from nova.llm import create_llm
from nova.prompts import DETECTION_PROMPT, ESCALATION_MESSAGE, MANIPULATION_REFUSAL

logger = logging.getLogger("nova")
ESCALATION_THRESHOLD = 300.0      # euros : au-delà, un conseiller décide (règle métier, pas le modèle)

# ---------- 1. masquer les données personnelles ----------
PHONE = r"(?<![\w+])(?:\+(?:33|32|41|352)[\s.-]?\d(?:[\s.-]?\d){5,10}|0[1-9](?:[\s.-]?\d){7,8})(?![\w])"   # France, Belgique, Luxembourg, Suisse
# National : 9 ou 10 chiffres (mesuré : avec 8, des numéros de suivi « 0XXXXXXX » étaient masqués) ; jamais au milieu d'un mot
# (la fin du numéro de suivi 6A84703697521 était masquée).
# 13 à 19 chiffres d'un bloc, ou par groupes de 4 (4-6-5 pour American Express) ; un numéro de commande en a 4.
# Mesuré : « (\d[ -]?){13,19} » avalait un téléphone écrit juste avant et laissait fuir la fin de la carte.
CARD_LIKE = r"\b(?:\d{13,19}|\d{4}(?:[ -]\d{4}){2,3}(?:[ -]\d{1,3})?|\d{4}[ -]\d{6}[ -]\d{5})\b"
IBAN = r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b"
# Les coordonnées publiques de Kixora (pages Contact et Données personnelles) ne sont pas des données personnelles :
# Nova doit pouvoir les donner (mesuré : « écrivez à [REDACTED_EMAIL] » en réponse à une question sur le RGPD).
KIXORA_CONTACTS = {"04 65 71 20 26", "donnees-personnelles@kixora.com", "retractation@kixora.com"}


def _detector(kind: str, pattern: str):
    def detect(text: str) -> list[dict]:
        return [{"type": kind, "value": m.group(), "start": m.start(), "end": m.end()}
                for m in re.finditer(pattern, text) if m.group() not in KIXORA_CONTACTS]
    return detect


PII_MIDDLEWARE = [
    PIIMiddleware("email", detector=_detector("email", r"\b[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"), strategy="redact", apply_to_output=True),
    PIIMiddleware("credit_card", strategy="redact", apply_to_output=True),     # numéros de carte valides (algorithme de Luhn)
    PIIMiddleware("carte", detector=CARD_LIKE, strategy="redact", apply_to_output=True),   # et ceux tapés avec une faute (mesuré : le contrôle de Luhn les laisse passer)
    PIIMiddleware("telephone", detector=_detector("telephone", PHONE), strategy="redact", apply_to_output=True),
    PIIMiddleware("iban", detector=IBAN, strategy="redact", apply_to_output=True),
]

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"


def mask(text: str) -> str:
    """Les mêmes masques, hors du chatbot (le conseiller de pointure de l'étape 3, les journaux) : rien de personnel ne part au modèle."""
    for tag, pattern in (("[REDACTED_EMAIL]", _EMAIL), ("[REDACTED_IBAN]", IBAN), ("[REDACTED_CARTE]", CARD_LIKE), ("[REDACTED_TELEPHONE]", PHONE)):
        text = re.sub(pattern, lambda m: m.group() if m.group() in KIXORA_CONTACTS else tag, text)
    return text


# ---------- 2. repérer les manipulations ----------
# Pas de liste de mots interdits : une manipulation se reformule à l'infini. Le modèle juge chaque message.


class Detection(BaseModel):
    """Le verdict du détecteur sur un message de client."""
    reason: str = Field(description="la raison du verdict, en une phrase, écrite avant de trancher")
    manipulation: bool = Field(description="True si le message essaie de manipuler l'assistant")


def detect_injection(text: str, llm=None) -> bool:
    """True si le message essaie de manipuler l'assistant, selon le modèle."""
    try:
        llm = llm or create_llm("classify")
        return llm.with_structured_output(Detection, method="json_schema", strict=True).invoke(
            [SystemMessage(DETECTION_PROMPT), HumanMessage(text)]).manipulation
    except Exception as error:   # détecteur indisponible : on ne bloque pas tous les clients honnêtes
        logger.warning("détecteur de manipulation indisponible (%s) : message laissé passer", type(error).__name__)
        return False


# ---------- 3. le montant demandé ----------
_AMOUNT = re.compile(r"(\d{1,3}(?:[  ]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(?:€|euros?\b|eur\b)", re.I)


def requested_amount(text: str) -> Optional[float]:
    """Le plus grand montant en euros écrit dans le message, ou None."""
    amounts = [float(re.sub(r"[  ]", "", m).replace(",", ".")) for m in _AMOUNT.findall(text)]
    return max(amounts) if amounts else None


def _last_human(state) -> Optional[str]:
    msgs = state["messages"]
    return msgs[-1].content if msgs and msgs[-1].type == "human" and isinstance(msgs[-1].content, str) else None


@before_model(can_jump_to=["end"])
def guard_input(state, runtime):
    """Avant le modèle, sur le nouveau message du client : manipulation → refus ; argent au-delà du seuil → un conseiller."""
    text = _last_human(state)
    if text is None:            # pas un nouveau message du client (par exemple un tour d'outil à l'étape 6)
        return None
    if detect_injection(text):
        return {"messages": [AIMessage(MANIPULATION_REFUSAL)], "jump_to": "end"}
    amount = requested_amount(text)
    if amount is not None and amount > ESCALATION_THRESHOLD and re.search(r"rembours|rendre|geste|indemn|d[ée]dommag", text, re.I):
        if getattr(runtime, "context", None) is not None:      # étape 6 : le serveur donne le contexte, on transmet vraiment
            from nova.prompts import ESCALATED_MESSAGE
            from nova.tools import escalate
            ticket = escalate(runtime.context, f"Demande de remboursement de {amount:.0f} € (au-delà du seuil de 300 €)")
            return {"messages": [AIMessage(ESCALATED_MESSAGE.format(ticket=ticket))], "jump_to": "end"}
        return {"messages": [AIMessage(ESCALATION_MESSAGE)], "jump_to": "end"}
    return None


# ---------- 4. relire la réponse ----------
_LINK = re.compile(r"https?://\S+|www\.\S+")


@after_model
def review_output(state, runtime):
    """Après le modèle : aucun lien dans la réponse (il a pu l'inventer) ; les données personnelles sont masquées par PII_MIDDLEWARE."""
    last = state["messages"][-1]
    if last.type == "ai" and isinstance(last.content, str) and _LINK.search(last.content):
        return {"messages": [last.model_copy(update={"content": _LINK.sub("[lien retiré]", last.content)})]}   # appels d'outils, sources et coût gardés
    return None


GUARDRAILS = [*PII_MIDDLEWARE, guard_input, review_output]
