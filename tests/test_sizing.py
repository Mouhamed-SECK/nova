"""Étape 3 · le conseiller de pointure, sans réseau : la fiche, les questions décidées par le code, le vote, et l'enchaînement
avec un faux modèle."""
import json
from pathlib import Path

from nova import sizing
from nova.prompts import ADVICE_PROMPT, PROFILE_EXAMPLES
from nova.schemas import FootProfile, SizeAdvice

DATA = Path(__file__).resolve().parent.parent / "data"


def profile(**kw):
    base = dict(line="Kix Runner 01", usual_size="42", foot_length_cm=None, wide_foot=None, thick_socks=False, thick_insoles=False)
    return FootProfile(**{**base, **kw})


def advice(size):
    return SizeAdvice(reasoning="…", size=size, explanation=f"Prenez du {size}.")


def test_le_raisonnement_vient_en_premier():
    assert list(SizeAdvice.model_fields)[0] == "reasoning"   # le modèle écrit dans l'ordre des champs : il raisonne, puis conclut


def test_le_code_pose_la_question_qui_manque():
    assert sizing.missing_question(profile(line=None)).choices == list(sizing.LINES)
    assert sizing.missing_question(profile(usual_size=None)).text == sizing.QUESTION_SIZE
    assert sizing.missing_question(profile(usual_size=None, foot_length_cm=26.3)) is None
    assert sizing.missing_question(profile(line="Aero Mid")).text == sizing.QUESTION_WIDTH   # forme étroite : la largeur compte
    assert sizing.missing_question(profile(line="Aero Mid", wide_foot=True)) is None
    assert sizing.missing_question(profile()) is None


def test_deux_conseils_sur_trois_font_la_pointure():
    a = sizing.decide("Volt Low", [advice("42,5"), advice("42.5"), advice("43")])
    assert (a.kind, a.size, a.votes) == ("advice", "42,5", "2 sur 3")


def test_trois_conseils_differents_le_client_mesure_son_pied():
    assert sizing.decide("Volt Low", [advice("42"), advice("42,5"), advice("43")]).text == sizing.QUESTION_MEASURE


def test_une_pointure_qui_n_existe_pas_ne_compte_pas():
    """La Kix Runner 01 n'existe pas en demi-pointures : deux conseils à 42,5 sont écartés, il reste un seul 43."""
    assert sizing.decide("Kix Runner 01", [advice("42,5"), advice("42,5"), advice("43")]).kind == "question"
    assert "44,5" in sizing.available_sizes("Terra Trail") and "45,5" not in sizing.available_sizes("Terra Trail")


def test_chaque_conseil_lit_le_guide_de_son_modele():
    guide = sizing.guide_for("Terra Trail")
    assert "## Terra Trail" in guide and "Tableau général des équivalences" in guide and "## Volt Low" not in guide


def test_exemples_hors_du_jeu_de_mesure():
    """Un exemple repris de data/size_cases.json ferait paraître le conseiller meilleur qu'il n'est."""
    cases = {m for c in json.load(open(DATA / "size_cases.json", encoding="utf-8"))["cases"] for m in c["messages"]}
    assert PROFILE_EXAMPLES and not any(m in cases for m, _ in PROFILE_EXAMPLES)
    assert all(FootProfile.model_validate_json(f) for _, f in PROFILE_EXAMPLES)
    assert all(w in ADVICE_PROMPT for w in ("Rôle", "Tâche", "Règles", "Format", "Exemple"))


class FakeModel:
    """Un faux modèle : la fiche demandée, puis les conseils donnés dans l'ordre ; il note ce qu'il reçoit."""
    def __init__(self, fiche, sizes):
        self.fiche, self.sizes, self.seen = fiche, list(sizes), []

    def with_structured_output(self, schema, **kwargs):
        model = self
        class R:
            def invoke(self, messages):
                model.seen.append((schema.__name__, messages))
                return model.fiche if schema is FootProfile else advice(model.sizes.pop(0))
        return R()


def test_l_enchainement_fiche_puis_trois_conseils():
    llm = FakeModel(profile(line="Volt Low"), ["42,5", "42,5", "42,5"])
    a = sizing.size_advice(["Volt Low, je fais du 42."], llm)
    assert (a.kind, a.line, a.size, a.votes) == ("advice", "Volt Low", "42,5", "3 sur 3")
    assert [name for name, _ in llm.seen] == ["FootProfile", "SizeAdvice", "SizeAdvice", "SizeAdvice"]
    assert "Client : Volt Low, je fais du 42." in llm.seen[0][1][-1].content
    assert "## Volt Low" in llm.seen[1][1][0].content


def test_il_manque_le_modele_aucun_conseil_demande():
    llm = FakeModel(profile(line=None), [])
    assert sizing.size_advice(["Je fais du 42."], llm).kind == "question" and len(llm.seen) == 1
