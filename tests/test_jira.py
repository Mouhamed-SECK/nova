"""Étape 6 (option) · Jira ne doit jamais faire échouer une escalade : sans configuration rien ne part, en cas de panne on continue."""
from nova import jira

ENV = {"JIRA_EMAIL": "sav@kixora.test", "JIRA_API_TOKEN": "jeton-de-test", "JIRA_CLOUD_ID": "cloud-test", "JIRA_PROJECT": "SAV"}


def test_sans_configuration_rien_ne_part(monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    assert not jira.configured()
    assert jira.create_issue("Colis perdu", "ticket 1") is None


def test_jira_en_panne_ne_bloque_pas(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)

    async def broken(summary, description):
        raise ConnectionError("Jira injoignable")
    monkeypatch.setattr(jira, "_create", broken)
    assert jira.create_issue("Colis perdu", "ticket 1") is None


def test_cle_du_ticket_renvoyee(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)

    async def ok(summary, description):
        return "SAV-12"
    monkeypatch.setattr(jira, "_create", ok)
    assert jira.create_issue("Colis perdu", "ticket 1") == "SAV-12"
    # 09/12 : la réponse réelle du serveur MCP est une liste de blocs ; la clé y était manquée (ticket créé, numéro perdu)
    assert jira.issue_key([{"type": "text", "text": '{"key":"SAV-7","id":"10031"}'}], "SAV") == "SAV-7"
    assert jira.issue_key("aucun ticket", "SAV") is None
