"""Étape 6 · confirmer ou annuler ce que Nova a préparé : du CODE, pas le modèle.
Idempotent : la mise à jour ne passe que si l'action est encore « préparée » ; un double clic ne crée qu'un seul retour.
Le client confirme par les boutons de la page, qui désignent l'action sans ambiguïté (09/12 : plus de « oui » tapé lu par
des expressions régulières, trop fragile ; un « oui » écrit va à l'agent, qui renvoie vers le bouton)."""
import json
from datetime import date

from nova.tools import eur


def pending(pool, customer_id: str) -> dict | None:
    """L'action en attente de confirmation du client, s'il y en a une (préparée il y a moins de 30 minutes)."""
    with pool.connection() as conn:
        row = conn.execute("SELECT id, kind, payload FROM actions WHERE customer_id = %s AND status = 'préparée' "
                           "AND created_at > now() - interval '30 minutes' ORDER BY created_at DESC LIMIT 1", (customer_id,)).fetchone()
    return {"id": str(row["id"]), "kind": row["kind"], "payload": row["payload"]} if row else None


def decide(pool, customer_id: str, action_id: str, confirm: bool) -> str:
    """Confirme ou annule une action du client ; renvoie le message à afficher. Une action déjà décidée ne bouge plus."""
    with pool.connection() as conn, conn.transaction():
        row = conn.execute("UPDATE actions SET status = %s, decided_at = now() WHERE id = %s AND customer_id = %s AND status = 'préparée' "
                           "AND created_at > now() - interval '30 minutes' RETURNING kind, payload", ("confirmée" if confirm else "annulée", action_id, customer_id)).fetchone()
        if not row:
            return "Cette demande a déjà été traitée, ou elle a expiré : redemandez-la à Nova si besoin."
        if not confirm:
            return "C'est annulé : rien n'a été enregistré."
        p = row["payload"]
        if row["kind"] == "retour":
            return_id = f"RET-{conn.execute("SELECT nextval('return_number') AS n").fetchone()['n']}"
            conn.execute("UPDATE orders SET status = 'retour en cours', details = details || %s::jsonb WHERE number = %s AND customer_id = %s",
                         (json.dumps({"return": {"return_id": return_id, "items": p["items"], "status": "demandé"}}, ensure_ascii=False),
                          p["order"], customer_id))
            return (f"C'est enregistré : retour {return_id} pour la commande {p['order']}. L'étiquette prépayée arrive par e-mail dans l'heure ; "
                    f"déposez le colis en point relais sous 14 jours. Le remboursement de {eur(p['amount'])} suit la réception et le contrôle.")
        if row["kind"] == "commande":          # une vraie commande, en attente de paiement : rien n'est promis que la base ne contienne
            number = str(conn.execute("SELECT nextval('order_number') AS n").fetchone()["n"])
            items = [{"reference": p["reference"], "name": p["name"], "colorway": p["colorway"], "size": p["size"], "qty": p["quantity"],
                      "unit_price": round(p["total"] / p["quantity"], 2)}]
            details = {"number": number, "order_date": date.today().isoformat(), "status": "en attente de paiement", "items": items,
                       "total": p["total"], "payment": {"method": "à régler"}}
            conn.execute("INSERT INTO orders (number, customer_id, placed_at, status, payment, total_eur, items, details) "
                         "VALUES (%s, %s, now(), 'en attente de paiement', 'à régler', %s, %s, %s)",
                         (number, customer_id, p["total"], json.dumps(items, ensure_ascii=False), json.dumps(details, ensure_ascii=False)))
            return (f"C'est enregistré : commande {number}, {p['quantity']} × {p['name']} {p['colorway']} en {p['size']}, {eur(p['total'])} "
                    "hors livraison. Elle attend votre paiement : réglez-la depuis votre compte sur le site.")
        return "C'est enregistré."

