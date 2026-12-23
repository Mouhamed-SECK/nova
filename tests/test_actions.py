"""Étape 6 · ce que le code décide seul, sans modèle : les noms de produits des clients, les montants."""
from nova.tools import eur, find_product


def test_les_mots_des_clients_trouvent_le_produit():
    assert find_product("lots de chaussettes")["name"] == "Chaussettes par 3"
    assert find_product("volt low")["name"] == "Volt Low"          # pas le drop « Volt Low Lumières de Lyon »
    assert find_product("Volt High") is None


def test_montants_a_la_francaise():
    assert eur(79) == "79,00 €" and eur(1234.5) == "1 234,50 €" and eur(300, 0) == "300 €"
