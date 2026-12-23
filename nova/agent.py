"""Nova, l'agent du service client de Kixora (étape 2 : il discute et se souvient ; les outils arrivent à l'étape 6).

Un agent create_agent (lab 2.10), dont la mémoire est un checkpointer PostgreSQL : chaque client a son fil (thread_id),
retrouvé à chaque visite. Avant chaque appel, on ne coupe que ce qui PART au modèle : l'historique complet reste en base.
"""
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import trim_messages
from langchain_core.messages.utils import count_tokens_approximately

from nova.config import MEMORY_BUDGET_TOKENS
from nova.llm import create_llm
from nova.prompts import AGENT_PROMPT, PROMPT_VERSION, SYSTEM_PROMPT


@wrap_model_call
def keep_recent(request, handler):
    """Envoie au modèle le tour en cours en entier, précédé des derniers échanges qui tiennent dans le budget.
    Le tour en cours (le message du client et, à l'étape 6, les résultats d'outils) n'est jamais coupé : sinon le modèle perdrait la question."""
    msgs = request.messages
    start = max((i for i, m in enumerate(msgs) if m.type == "human"), default=0)
    earlier = trim_messages(msgs[:start], max_tokens=MEMORY_BUDGET_TOKENS, strategy="last",
                            token_counter=count_tokens_approximately, start_on="human")
    return handler(request.override(messages=earlier + msgs[start:]))


def build_nova(checkpointer, llm=None, tools=(), middleware=(), context_schema=None):
    """Crée Nova : le modèle, ses consignes, sa mémoire, et ses outils et ses garde-fous quand on les donne."""
    prompt = SYSTEM_PROMPT + (AGENT_PROMPT if tools else "")
    return create_agent(llm or create_llm("act" if tools else "chat"), tools=list(tools), system_prompt=prompt,
                        checkpointer=checkpointer, context_schema=context_schema, middleware=[*middleware, keep_recent])


@dataclass
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    sources: list = field(default_factory=list)   # étape 5 : les passages de la documentation qui ont servi


def reply(nova, thread_id: str, message: str, context=None) -> Reply:
    """Un tour de conversation dans le fil du client ; le coût du tour (tokens) et les sources reviennent avec la réponse."""
    config = {"configurable": {"thread_id": thread_id}, "metadata": {"prompt_version": PROMPT_VERSION}}   # la version des consignes, dans chaque trace
    # durability="exit" : un seul enregistrement du fil par tour, à la fin (au lieu d'un par étape du graphe : la base grossit 9 fois moins vite)
    state = nova.invoke({"messages": [{"role": "user", "content": message}]}, config, context=context, durability="exit")
    msgs = state["messages"]
    start = max(i for i, m in enumerate(msgs) if m.type == "human")
    turn = msgs[start:]
    last = msgs[-1]
    used = [m.usage_metadata for m in turn if m.type == "ai" and getattr(m, "usage_metadata", None)]
    sources = list(last.additional_kwargs.get("sources", []))                       # étape 5 (recherche avant le modèle)
    for m in turn:
        if m.type == "tool" and m.name == "search_docs" and isinstance(m.artifact, list):
            sources += m.artifact                                                    # étape 6 (outil search_docs)
    text = last.content if isinstance(last.content, str) else str(last.content)
    return Reply(text, sum(u.get("input_tokens", 0) for u in used), sum(u.get("output_tokens", 0) for u in used), sources)


def add_exchange(nova, thread_id: str, message: str, answer: str):
    """Ajoute au fil un échange décidé par le code (un clic sur Confirmer ou Annuler) : la conversation reste complète."""
    from langchain_core.messages import AIMessage, HumanMessage
    nova.update_state({"configurable": {"thread_id": thread_id}}, {"messages": [HumanMessage(message), AIMessage(answer)]})


def history(nova, thread_id: str) -> list[dict]:
    """La conversation enregistrée du client (pour l'afficher à son retour) : ses messages et ceux de Nova."""
    snap = nova.get_state({"configurable": {"thread_id": thread_id}})
    out, found = [], []
    for m in (snap.values or {}).get("messages", []):
        if m.type == "tool" and m.name == "search_docs" and isinstance(m.artifact, list):
            found += m.artifact                                    # les sources trouvées par l'outil pendant ce tour
        if m.type in ("human", "ai") and isinstance(m.content, str) and m.content.strip() and not getattr(m, "tool_calls", None):
            sources = [*m.additional_kwargs.get("sources", []), *found] if m.type == "ai" else []
            out.append({"role": "client" if m.type == "human" else "nova", "text": m.content, "sources": sources})
            found = [] if m.type == "ai" else found
    return out
