"""Étape 6 (option) · le ticket du conseiller, copié dans Jira par le serveur MCP officiel d'Atlassian (Rovo MCP).
Sans configuration, rien ne part : le ticket reste dans la base, et la page conseiller suffit.
Avec JIRA_EMAIL, JIRA_API_TOKEN (jeton aux portées « agent-interface »), JIRA_CLOUD_ID et JIRA_PROJECT dans l'environnement,
l'escalade crée aussi un ticket Jira. Ce n'est PAS le modèle qui appelle Jira : c'est notre code, avec un seul outil
(createJiraIssue), sur un seul projet (moindre privilège). L'authentification par jeton doit être activée par l'administrateur
du site Atlassian ; sinon, le serveur MCP n'accepte qu'OAuth 2.1."""
import asyncio
import base64
import logging
import os
import re

from langchain_mcp_adapters.client import MultiServerMCPClient

MCP_URL = "https://mcp.atlassian.com/v2/mcp"
log = logging.getLogger("nova.jira")


def configured() -> bool:
    return all(os.environ.get(k) for k in ("JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_CLOUD_ID", "JIRA_PROJECT"))


async def _create(summary: str, description: str) -> str | None:
    token = base64.b64encode(f"{os.environ['JIRA_EMAIL']}:{os.environ['JIRA_API_TOKEN']}".encode()).decode()
    client = MultiServerMCPClient({"atlassian": {"transport": "streamable_http", "url": MCP_URL,
                                                 "headers": {"Authorization": f"Basic {token}"}}})
    tools = {t.name: t for t in await client.get_tools()}
    result = await tools["createJiraIssue"].ainvoke({
        "cloudId": os.environ["JIRA_CLOUD_ID"], "projectKey": os.environ["JIRA_PROJECT"],
        "issueTypeName": os.environ.get("JIRA_ISSUE_TYPE", "Task"), "summary": summary, "description": description})
    return issue_key(result, os.environ["JIRA_PROJECT"])


def issue_key(result, project: str) -> str | None:
    """La clé « PROJET-123 » dans la réponse du serveur MCP (09/12 : une liste de blocs de contenu, du JSON échappé)."""
    found = re.search(rf"\b{re.escape(project)}-\d+\b", result if isinstance(result, str) else str(result))
    return found.group(0) if found else None


def create_issue(summary: str, description: str, timeout: float = 20) -> str | None:
    """La clé du ticket Jira (ex. « SAV-12 »), ou None si Jira n'est pas configuré ou ne répond pas : l'escalade ne doit jamais
    échouer à cause de Jira, le ticket local fait foi."""
    if not configured():
        return None
    try:
        return asyncio.run(asyncio.wait_for(_create(summary, description), timeout))
    except Exception as exc:                    # Jira injoignable, jeton refusé, schéma changé : on le note, le client n'en voit rien
        log.warning("ticket Jira non créé : %s", type(exc).__name__)
        return None
