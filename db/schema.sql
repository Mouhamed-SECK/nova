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


CREATE TABLE IF NOT EXISTS tickets (               -- étape 6 : une demande transmise à un conseiller (copiée dans Jira si configuré)
    id            bigserial PRIMARY KEY,
    customer_id   text NOT NULL REFERENCES customers(id),
    thread_id     text NOT NULL,
    category      text NOT NULL,
    urgency       text NOT NULL,
    summary       text NOT NULL,
    order_number  text,
    status        text NOT NULL DEFAULT 'ouvert',  -- ouvert, transmis à un conseiller, résolu
    external_ref  text,                            -- étape 6 : le ticket Jira, s'il y en a un
    created_at    timestamptz NOT NULL DEFAULT now()
);
-- Un seul ticket non résolu par conversation : deux messages rapprochés ne créent pas deux tickets (la base le garantit, pas le code).
CREATE UNIQUE INDEX IF NOT EXISTS tickets_one_open ON tickets(thread_id) WHERE status <> 'résolu';

CREATE TABLE IF NOT EXISTS actions (               -- étape 6 : ce que Nova prépare, et ce que le client confirme
    id            uuid PRIMARY KEY,                -- l'identifiant porté par les boutons Confirmer / Annuler
    customer_id   text NOT NULL REFERENCES customers(id),
    kind          text NOT NULL,                   -- retour, échange, commande
    payload       jsonb NOT NULL,
    status        text NOT NULL DEFAULT 'préparée' CHECK (status IN ('préparée', 'confirmée', 'annulée', 'expirée')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    decided_at    timestamptz
);
CREATE INDEX IF NOT EXISTS actions_pending ON actions(customer_id) WHERE status = 'préparée';
-- Des numéros tirés par la base : uniques même si deux clients confirment au même instant.
CREATE SEQUENCE IF NOT EXISTS return_number START 4901;   -- RET-4901, RET-4902…
CREATE SEQUENCE IF NOT EXISTS order_number START 9001;    -- les commandes passées avec Nova

CREATE TABLE IF NOT EXISTS usage (                 -- étape 7 : messages par client et par jour (plafond de coût)
    customer_id   text NOT NULL REFERENCES customers(id),
    day           date NOT NULL DEFAULT current_date,
    messages      integer NOT NULL DEFAULT 0,
    PRIMARY KEY (customer_id, day)
);
