"""Étape 7 · les défenses de production, sans réseau ni base : le modèle de secours, un message à la fois par conversation."""
import pytest
from fastapi import HTTPException

from app import main
from nova.llm import create_fallback_llm


def test_modele_de_secours_configure_par_l_environnement(monkeypatch):
    monkeypatch.delenv("NOVA_FALLBACK_PROVIDER", raising=False)
    assert create_fallback_llm() is None                                    # pas configuré : pas de secours
    monkeypatch.setenv("NOVA_FALLBACK_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    llm = create_fallback_llm()
    assert (llm.model_name, str(llm.openai_api_base)) == ("openai/gpt-oss-20b", "https://api.groq.com/openai/v1")


def test_un_seul_message_a_la_fois_par_conversation():
    first = main.one_turn("CL-1007")
    next(first)                                                              # un premier message est en cours
    with pytest.raises(HTTPException) as refused:
        next(main.one_turn("CL-1007"))
    assert refused.value.status_code == 409
    next(main.one_turn("CL-1008"))                                           # un autre client n'attend pas
    first.close()                                                            # la réponse est partie : la conversation se libère
    next(main.one_turn("CL-1007"))
    main.BUSY.clear()
