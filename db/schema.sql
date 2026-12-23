-- Le schéma de la base de Nova (fourni) : quatre tables métier. La mémoire des conversations est créée à part par le
-- checkpointer de LangGraph (PostgresSaver.setup()), et les vecteurs de la documentation par langchain-postgres (étape 5).
-- Rejouable sans risque (IF NOT EXISTS) : python db/setup.py

CREATE TABLE IF NOT EXISTS customers (
    id           text PRIMARY KEY,                 -- CL-1007
    first_name   text NOT NULL,
    last_name    text NOT NULL,
    email        text NOT NULL UNIQUE,
    city         text,
    country      text NOT NULL DEFAULT 'FR',       -- FR, BE, LU, CH
    club_points  integer NOT NULL DEFAULT 0,
    created_at   date NOT NULL,
    details      jsonb NOT NULL DEFAULT '{}'      -- l'enregistrement complet (adresse, pointure, préférences…)
);

CREATE TABLE IF NOT EXISTS orders (
    number        text PRIMARY KEY,                -- 8842 (4 chiffres)
    customer_id   text NOT NULL REFERENCES customers(id),
    placed_at     timestamptz NOT NULL,
    status        text NOT NULL,                   -- en préparation, expédiée, en transit, livrée, retard, perdue, retour en cours, remboursée, partiellement remboursée, annulée
    carrier       text,
    tracking      text,
    delivery_due  date,
    delivered_at  date,
    payment       text NOT NULL,                   -- Carte bancaire, PayPal, Apple Pay, Carte cadeau, 3 fois…
    total_eur     numeric(8, 2) NOT NULL,
    items         jsonb NOT NULL,                  -- [{reference, name, size, qty, unit_price, final_sale, personalised}]
    events        jsonb NOT NULL DEFAULT '[]',     -- le suivi du transporteur : [{date, label}]
    details       jsonb NOT NULL DEFAULT '{}'      -- l'enregistrement complet (envois, remise, adresse, retours…)
);
CREATE INDEX IF NOT EXISTS orders_customer ON orders(customer_id);




