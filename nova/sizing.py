"""Étape 3 · le conseiller de pointure (module 3). Le client dit quel modèle l'intéresse et sa pointure habituelle (ou la longueur
de son pied) ; Nova conseille une pointure Kixora, à partir du guide des tailles.

Ce n'est pas un agent : c'est un enchaînement de prompts, dans un ordre fixé par le code. Le modèle ne choisit jamais l'étape suivante.
1. lire la fiche du client (sortie structurée, quelques exemples) ;
2. s'il manque une information, le code pose la question ;
3. conseiller, en raisonnant sur la partie du guide qui concerne ce modèle, trois fois ;
4. le code compte les conseils (self-consistency) : deux sur trois d'accord, c'est la pointure ; sinon, une question au client.
Au module 6, cette fonction devient un outil de l'agent : c'est lui qui décidera quand l'appeler."""
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from nova.llm import create_llm
from nova.prompts import ADVICE_PROMPT, PROFILE_EXAMPLES, PROFILE_PROMPT
from nova.schemas import LINES, FootProfile, SizeAdvice

GUIDE = Path(__file__).resolve().parent.parent / "docs-kixora" / "docs" / "produits" / "guide-tailles-sneakers.md"
HALF_SIZES = {"Volt Low", "Terra Trail"}   # les deux lignes en demi-pointures, de 38,5 à 44,5
VOTES = 3

QUESTION_LINE = "Pour quel modèle cherchez-vous votre pointure ?"
QUESTION_SIZE = ("Quelle pointure faites-vous d'habitude ? Si vous hésitez, mesurez votre pied en centimètres, talon contre un mur : "
                 "c'est le repère le plus fiable.")
QUESTION_WIDTH = "L'Aero Mid est une forme étroite : avez-vous le pied plutôt large, ou un cou-de-pied fort ?"
QUESTION_MEASURE = ("Je ne peux pas trancher avec certitude. Pouvez-vous mesurer votre pied en centimètres, en fin de journée, "
                    "talon contre un mur ? Je vous donnerai alors la pointure exacte.")


@dataclass
class Answer:
    """Ce que reçoit la page : une question (avec ses réponses en boutons), ou un conseil de pointure."""
    kind: str                                       # « question » ou « advice »
    text: str
    choices: list[str] = field(default_factory=list)
    line: str | None = None
    size: str | None = None
    votes: str | None = None                        # « 3 sur 3 » : l'accord des conseils


# ---------- Fourni : le guide des tailles et les pointures qui existent ----------
def _sections() -> dict[str, str]:
    text = GUIDE.read_text(encoding="utf-8")
    parts = re.split(r"^## ", text, flags=re.M)
    return {p.split("\n", 1)[0].strip(): p for p in parts[1:]}


def guide_for(line: str) -> str:
    """La partie du guide utile pour un modèle : le chaussant de chaque ligne, les équivalences, la section du modèle."""
    s = _sections()
    own = next(v for k, v in s.items() if k.startswith(line))
    return "\n\n".join("## " + p for p in (s["Le chaussant de chaque ligne en un coup d'œil"], s["Tableau général des équivalences"], own))


def available_sizes(line: str) -> set[str]:
    """Les pointures qui existent pour un modèle : du 36 au 47, et les demi-pointures de 38,5 à 44,5 pour deux lignes."""
    sizes = {str(n) for n in range(36, 48)}
    if line in HALF_SIZES:
        sizes |= {f"{n},5" for n in range(38, 45)}
    return sizes


def normalize(size: str) -> str:
    """« 42.5 », « 42,5 », « EU 42,5 » → « 42,5 » ; « 42.0 » → « 42 »."""
    m = re.search(r"\d{2}(?:[.,]\d)?", size or "")
    return m.group().replace(".", ",").removesuffix(",0") if m else ""


def transcript(messages: list[str]) -> str:
    return "\n".join(f"Client : {m}" for m in messages)


# ---------- À écrire ----------
def read_profile(messages: list[str], llm=None) -> FootProfile:
    """La fiche du client, lue dans ses messages par le modèle (température 0), avec les exemples de PROFILE_EXAMPLES."""
    raise NotImplementedError('Étape 3 · à vous : create_llm("classify") (ou llm), with_structured_output(FootProfile, method="json_schema", strict=True), PROFILE_PROMPT suivi des exemples, puis transcript(messages)')


def advise(profile: FootProfile, llm=None) -> SizeAdvice:
    """Un conseil de pointure, raisonné sur la partie du guide qui concerne le modèle du client."""
    raise NotImplementedError('Étape 3 · à vous : create_llm("chat") (ou llm) pour que les trois conseils puissent différer, with_structured_output(SizeAdvice, …), ADVICE_PROMPT et guide_for(profile.line) dans le message système, la fiche en JSON dans le message humain')


def missing_question(profile: FootProfile) -> Answer | None:
    """La question à poser si la fiche ne suffit pas pour conseiller ; None si elle suffit. C'est le code qui décide, pas le modèle."""
    raise NotImplementedError('Étape 3 · à vous : pas de modèle → QUESTION_LINE (les six modèles en boutons) ; ni pointure ni longueur → QUESTION_SIZE ; Aero Mid sans rien sur la largeur → QUESTION_WIDTH (deux boutons) ; sinon None')


def decide(line: str, advices: list[SizeAdvice]) -> Answer:
    """La self-consistency, tranchée par le code : les pointures qui n'existent pas pour ce modèle sont écartées, puis il faut deux
    conseils sur trois d'accord. Sinon, on ne devine pas : on demande au client de mesurer son pied."""
    raise NotImplementedError('Étape 3 · à vous : normaliser chaque pointure, écarter celles qui ne sont pas dans available_sizes(line), compter ; deux sur trois au moins → Answer("advice", …) avec l\'explication d\'un conseil majoritaire et « n sur 3 » ; sinon QUESTION_MEASURE')


def size_advice(messages: list[str], llm=None, votes: int = VOTES) -> Answer:
    """Le conseiller de pointure : lire la fiche, poser la question qui manque, sinon trois conseils en parallèle, puis le vote."""
    profile = read_profile(messages, llm)
    question = missing_question(profile)
    if question:
        return question
    with ThreadPoolExecutor(votes) as ex:
        advices = list(ex.map(lambda _: advise(profile, llm), range(votes)))
    return decide(profile.line, advices)
