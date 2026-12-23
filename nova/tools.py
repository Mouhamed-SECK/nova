"""Étape 6 · Nova agit : les outils de l'agent, sur les vraies tables de Kixora (module 6).

Deux principes de production (OWASP, « agence excessive ») :
- moindre privilège : chaque outil ne voit que le client connecté ; son identifiant vient du serveur (runtime.context),
  jamais du modèle. Une commande d'un autre client reçoit la même réponse qu'une commande qui n'existe pas ;
- les règles dans le code : délais, vente finale, personnalisation, seuil de 300 €, quantités ; et rien n'est enregistré
  sans la confirmation du client (les outils PRÉPARENT une action, le client la confirme avec les boutons).
"""
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from langchain.tools import ToolRuntime, tool

from nova import jira, rag

DATA = Path(__file__).resolve().parent.parent / "data"
TODAY = date.fromisoformat(os.environ.get("NOVA_TODAY", "2026-03-12"))   # date de démonstration (données de sept. 2025 à mars 2026) ; en production : date.today()
RETURN_WINDOW_DAYS = 30                # retour gratuit sous 30 jours après la livraison
ADVISOR_THRESHOLD = 300.0              # au-delà, un conseiller valide le remboursement
MAX_IDENTICAL_ITEMS = 5                # par commande, même article et même taille
CATALOG = json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))


@dataclass
class NovaContext:
    """Ce que le serveur donne aux outils à chaque tour : le client connecté, la base, la documentation."""
    customer_id: str
    pool: object
    docs: object = None
    thread_id: str = ""          # le fil de la conversation (pour rattacher les tickets)


def eur(x: float, decimals: int = 2) -> str:
    """79.0 → « 79,00 € » : les montants comme le client les lit."""
    return f"{x:,.{decimals}f}".replace(",", " ").replace(".", ",") + " €"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("é", "e").replace("è", "e").replace("ê", "e"))


# Les mots des clients pour nos produits (mesuré sur les scénarios : « lots de chaussettes », « sweat », « jogging »…)
ALIASES = {"chaussette": "Chaussettes par 3", "socks": "Chaussettes par 3", "sweat": "Hoodie Essential", "hoodie": "Hoodie Essential",
           "tshirt": "T-shirt Core", "teeshirt": "T-shirt Core", "jogging": "Track Pant", "pantalon": "Track Pant", "veste": "Veste Coach",
           "sac": "Sac Daypack", "lacet": "Lacets", "kit": "Kit d'entretien", "entretien": "Kit d'entretien", "cartecadeau": "Carte cadeau Kixora"}


def find_product(name: str) -> dict | None:
    """Le produit du catalogue que le client désigne (nom exact, partiel, ou mot courant)."""
    n = _norm(name)
    if not n:
        return None
    exact = [x for x in CATALOG if n in _norm(x["name"]) or _norm(x["name"]) in n]
    if exact:
        return min(exact, key=lambda x: len(x["name"]))          # « Volt Low » plutôt que le drop « Volt Low Lumières de Lyon »
    alias = next((v for k, v in ALIASES.items() if k in n), None)
    return next((x for x in CATALOG if x["name"] == alias), None)


def _own_order(ctx: NovaContext, number: str) -> dict | None:
    number = re.sub(r"\D", "", number or "")
    with ctx.pool.connection() as conn:
        row = conn.execute("SELECT details FROM orders WHERE number = %s AND customer_id = %s", (number, ctx.customer_id)).fetchone()
    return row["details"] if row else None


def _not_found(number: str) -> str:
    return f"Aucune commande {number} dans le compte du client. Demandez-lui de vérifier le numéro (4 chiffres, dans l'e-mail de confirmation)."


def _delay_note(order: dict) -> str | None:
    if order.get("delivery_date") or not order.get("estimated_delivery_date"):
        return None
    late = (TODAY - date.fromisoformat(order["estimated_delivery_date"])).days
    if late > 7:
        return f"{late} jours de retard : au-delà de 7 jours, l'annulation et le remboursement sont de droit (conditions de vente)."
    if late > 2:
        return f"{late} jours de retard : une enquête peut être ouverte auprès du transporteur."
    return None


@tool
def get_order(order_number: str, runtime: ToolRuntime[NovaContext]) -> str:
    """Le statut d'une commande du client connecté : articles, transporteur, suivi, dates, retard, retour ou remboursement."""
    o = _own_order(runtime.context, order_number)
    if not o:
        return _not_found(order_number)
    keep = {k: o.get(k) for k in ("number", "order_date", "status", "items", "total", "shipping_method", "carrier", "ship_date",
                                  "estimated_delivery_date", "delivery_date", "relay_point", "customs_to_pay_chf", "partial_shipment",
                                  "shipments", "return", "refunds", "cancellation", "return_request_refused") if o.get(k) not in (None, [], {})}
    keep["payment"] = o["payment"].get("method")
    keep["dernier_suivi"] = o.get("tracking_events", [])[-3:]
    if note := _delay_note(o):
        keep["regle_retard"] = note
    return json.dumps(keep, ensure_ascii=False, default=str)


@tool
def check_stock(product: str, size: str, runtime: ToolRuntime[NovaContext], colorway: str = "") -> str:
    """Le stock d'un produit Kixora dans une pointure ou une taille (et un coloris si le client le précise), avec la date de réassort."""
    p = find_product(product)
    if not p:
        return f"Le produit « {product} » n'existe pas au catalogue de Kixora."
    size = size.replace(".", ",").strip()
    lines = []
    for cw, stock in p.get("stock_by_colorway", {}).items():
        if colorway and _norm(colorway) not in _norm(cw):
            continue
        if size not in stock:
            return f"{p['name']} n'existe pas en {size} (tailles proposées : {', '.join(stock)})."
        qty = stock[size]
        restock = p.get("restock_by_colorway", {}).get(cw, {}).get(size)
        lines.append(f"{p['name']} {cw} en {size} : " + (f"{qty} en stock" if qty else "épuisé" + (f", réassort prévu le {restock}" if restock else ", pas de réassort prévu")))
    return "\n".join(lines) or f"Pas de coloris « {colorway} » pour {p['name']} (coloris : {', '.join(p.get('stock_by_colorway', {}))})."


@tool(response_format="content_and_artifact")
def search_docs(question: str, runtime: ToolRuntime[NovaContext]):
    """Cherche dans le centre d'aide de Kixora (livraison, retours, paiement, tailles, garanties…). À utiliser pour toute règle ou information générale."""
    hits = rag.search(runtime.context.docs, question)
    if not hits:
        return "Aucun passage du centre d'aide ne répond à cette question.", []
    return "\n\n---\n\n".join(d.page_content for d, _ in hits), [rag.citation(d) for d, _ in hits]


def _prepare(ctx: NovaContext, kind: str, payload: dict) -> str:
    action_id = str(uuid.uuid4())
    with ctx.pool.connection() as conn, conn.transaction():      # les deux écritures ensemble, ou aucune
        conn.execute("UPDATE actions SET status = 'expirée', decided_at = now() WHERE customer_id = %s AND status = 'préparée'", (ctx.customer_id,))
        conn.execute("INSERT INTO actions (id, customer_id, kind, payload) VALUES (%s, %s, %s, %s)",
                     (action_id, ctx.customer_id, kind, json.dumps(payload, ensure_ascii=False)))
    return action_id


@tool
def request_return(order_number: str, reason: str, runtime: ToolRuntime[NovaContext], items: list[str] | None = None,
                   condition: str = "neuf") -> str:
    """Prépare le retour d'une commande livrée (ou de certains articles : leurs noms dans items). condition : « neuf », « porté »
    (le client dit les avoir portées dehors) ou « défectueux ». Rien n'est enregistré avant la confirmation du client."""
    ctx = runtime.context
    if condition.startswith("port"):
        return ("Un article porté n'est pas accepté dans le retour sous 30 jours (il est refusé au contrôle). Dans les 14 jours après la "
                "livraison, le droit de rétractation s'applique, avec un remboursement diminué de la perte de valeur ; en cas de défaut, "
                "c'est la garantie légale de conformité : proposez un conseiller.")
    if condition.startswith("d"):
        return "Un article défectueux relève de la garantie légale de conformité : utilisez escalate_to_human (un conseiller traite le défaut sous 1 jour ouvré)."
    o = _own_order(ctx, order_number)
    if not o:
        return _not_found(order_number)
    if o["status"] not in ("livrée",):
        return f"Commande {o['number']} au statut « {o['status']} » : un retour n'est possible que pour une commande livrée."
    if o.get("return"):
        return f"Un retour existe déjà pour la commande {o['number']} ({o['return'].get('return_id')}, {o['return'].get('status')})."
    deadline = date.fromisoformat(o["delivery_date"]) + timedelta(days=RETURN_WINDOW_DAYS)
    if TODAY > deadline:
        return (f"Délai de retour dépassé : livrée le {o['delivery_date']}, retour possible jusqu'au {deadline} inclus. "
                "Seul un défaut reste couvert (garantie légale de conformité, 2 ans) : proposez un conseiller si c'est le cas.")
    chosen = [it for it in o["items"] if not items or any(_norm(x) in _norm(it["name"] + it.get("colorway", "")) for x in items)]
    refused = [it for it in chosen if it.get("final_sale") or it.get("embroidery") or it["reference"] == "KX-GIFT"]
    ok = [it for it in chosen if it not in refused]
    if not ok:
        return ("Aucun de ces articles n'est retournable : " + ", ".join(
            f"{it['name']} ({'vente finale' if it.get('final_sale') else 'personnalisé' if it.get('embroidery') else 'carte cadeau'})" for it in refused) +
            ". Pour un article en vente finale, seul le droit de rétractation de 14 jours s'applique, retour à la charge du client.")
    amount = round(sum(it["unit_price"] * it["quantity"] for it in ok), 2)
    if amount > ADVISOR_THRESHOLD:
        return f"Retour de {eur(amount)} : au-delà de {eur(ADVISOR_THRESHOLD, 0)}, un conseiller doit le valider. Utilisez escalate_to_human."
    _prepare(ctx, "retour", {"order": o["number"], "items": [f"{it['name']} {it['colorway']} {it['size']}" for it in ok],
                                         "amount": amount, "reason": reason, "deadline": str(deadline)})
    note = (" Non retournables dans cette commande : " + ", ".join(it["name"] for it in refused) + ".") if refused else ""
    return (f"Retour préparé (en attente de confirmation du client) : {', '.join(it['name'] + ' ' + it['size'] for it in ok)}, "
            f"remboursement de {eur(amount)} après réception et contrôle, sur le moyen de paiement d'origine.{note} "
            f"Demandez au client de confirmer avec le bouton Confirmer.")


@tool
def place_order(product: str, size: str, quantity: int, runtime: ToolRuntime[NovaContext], colorway: str = "") -> str:
    """Prépare une commande d'un produit en stock (paiement et livraison se font ensuite sur le site). Rien n'est enregistré avant la confirmation."""
    ctx = runtime.context
    p = find_product(product)
    if not p:
        return f"Le produit « {product} » n'existe pas au catalogue de Kixora."
    if quantity < 1 or quantity > MAX_IDENTICAL_ITEMS:
        return f"Quantité impossible : {MAX_IDENTICAL_ITEMS} articles identiques au plus par commande."
    if p["reference"].startswith("KX-DROP"):
        if quantity > 1:
            return "Les éditions limitées (drops) sont vendues une paire par personne."
        with ctx.pool.connection() as conn:
            had = conn.execute("SELECT 1 FROM orders WHERE customer_id = %s AND items @> %s::jsonb AND status <> 'annulée'",
                               (ctx.customer_id, json.dumps([{"reference": p["reference"]}]))).fetchone()
        if had:
            return "Le client a déjà acheté une paire de ce drop : une paire par personne."
    stock = p.get("stock_by_colorway", {})
    cw = next((c for c in stock if not colorway or _norm(colorway) in _norm(c)), None)
    size = size.replace(".", ",").strip()
    if not cw or size not in stock[cw]:
        return f"{p['name']} {colorway} n'existe pas en {size}."
    if stock[cw][size] < quantity:
        return f"{p['name']} {cw} en {size} : stock insuffisant ({stock[cw][size]} disponible(s))."
    total = round(p["price"] * quantity, 2)
    _prepare(ctx, "commande", {"reference": p["reference"], "name": p["name"], "colorway": cw, "size": size,
                                           "quantity": quantity, "total": total})
    return (f"Commande préparée (en attente de confirmation) : {quantity} × {p['name']} {cw} en {size}, {eur(total)} hors livraison. "
            f"Demandez au client de confirmer avec le bouton Confirmer.")


def escalate(ctx: NovaContext, summary: str) -> int:
    """Passe le ticket de la conversation à « transmis à un conseiller » (ou le crée) ; copie dans Jira une seule fois. Renvoie son numéro.
    Appelée par l'outil escalate_to_human, et par le garde-fou des montants (étape 4) : une promesse de transmission est toujours tenue."""
    thread_id = ctx.thread_id or f"client-{ctx.customer_id}"
    with ctx.pool.connection() as conn:
        row = conn.execute("UPDATE tickets SET status = 'transmis à un conseiller', summary = %s WHERE thread_id = %s AND status <> 'résolu' "
                           "RETURNING id", (summary, thread_id)).fetchone()
        if not row:
            row = conn.execute("INSERT INTO tickets (customer_id, thread_id, category, urgency, summary, status) "
                               "VALUES (%s, %s, 'complaint', 'normale', %s, 'transmis à un conseiller') RETURNING id",
                               (ctx.customer_id, thread_id, summary)).fetchone()
    ticket_id = row["id"]
    with ctx.pool.connection() as conn:          # option : sans configuration, rien ne part ; un ticket n'est copié qu'une fois
        copied = conn.execute("SELECT external_ref FROM tickets WHERE id = %s", (ticket_id,)).fetchone()["external_ref"]
    if not copied and (key := jira.create_issue(f"[Nova] {summary}", f"Ticket Nova {ticket_id} · client {ctx.customer_id}")):
        with ctx.pool.connection() as conn:
            conn.execute("UPDATE tickets SET external_ref = %s WHERE id = %s", (key, ticket_id))
    return ticket_id


@tool
def escalate_to_human(summary: str, runtime: ToolRuntime[NovaContext]) -> str:
    """Transmet la demande à un conseiller (remboursement au-delà de 300 €, litige, défaut, annulation ou modification de commande,
    demande d'un humain, cas que Nova ne sait pas traiter). summary : la demande en une phrase, sans donnée personnelle."""
    ticket_id = escalate(runtime.context, summary)
    return (f"Demande transmise à un conseiller (ticket {ticket_id}). Les conseillers répondent sous 2 jours ouvrés "
            "(1 jour ouvré pour un colis perdu ou un défaut), du lundi au vendredi de 9 h à 18 h.")


TOOLS = [get_order, check_stock, search_docs, request_return, place_order, escalate_to_human]
