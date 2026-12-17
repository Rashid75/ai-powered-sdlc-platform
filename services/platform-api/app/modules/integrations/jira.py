"""Jira clients. ``SimulatedJira`` needs no network and is the default; ``LiveJira`` calls Jira
Cloud REST v3 over https with an API token resolved from the secrets manager."""

import base64
from typing import Any, Protocol

import httpx2

from app.core.errors import BusinessRuleError


class JiraClient(Protocol):
    def create_issue(
        self, issue_type: str, summary: str, description: str, parent_key: str | None
    ) -> tuple[str, str | None]: ...

    def get_issue(self, key: str) -> dict[str, Any]: ...


class SimulatedJira:
    def __init__(self, project_key: str, next_number: int) -> None:
        self.project_key, self.n = project_key, next_number

    def create_issue(
        self, issue_type: str, summary: str, description: str, parent_key: str | None
    ) -> tuple[str, str | None]:
        key = f"{self.project_key}-{self.n}"
        self.n += 1
        return key, None

    def get_issue(self, key: str) -> dict[str, Any]:
        raise BusinessRuleError("Simulated mode: send the issue content in the import request")


def _adf(text: str) -> dict[str, Any]:
    """Plain text -> Atlassian Document Format."""
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": line}]}
            for line in text.splitlines()
            if line.strip()
        ]
        or [{"type": "paragraph", "content": []}],
    }


class LiveJira:
    def __init__(self, base_url: str, project_key: str, email: str, token: str) -> None:
        if not base_url.startswith("https://"):
            raise BusinessRuleError("The Jira URL must use https")
        self.base, self.project_key = base_url.rstrip("/"), project_key
        auth = base64.b64encode(f"{email}:{token}".encode()).decode()
        self.headers = {"Authorization": f"Basic {auth}", "Accept": "application/json"}

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            r = httpx2.request(
                method, f"{self.base}{path}", headers=self.headers, timeout=20, **kwargs
            )
            r.raise_for_status()
        except httpx2.HTTPStatusError as exc:
            raise BusinessRuleError(f"Jira returned {exc.response.status_code}") from exc
        except httpx2.HTTPError as exc:
            raise BusinessRuleError("Jira could not be reached") from exc
        data: dict[str, Any] = r.json()
        return data

    def create_issue(
        self, issue_type: str, summary: str, description: str, parent_key: str | None
    ) -> tuple[str, str | None]:
        fields: dict[str, Any] = {
            "project": {"key": self.project_key},
            "summary": summary[:250],
            "issuetype": {"name": issue_type},
            "description": _adf(description),
        }
        if parent_key:
            fields["parent"] = {"key": parent_key}
        data = self._call("POST", "/rest/api/3/issue", json={"fields": fields})
        return str(data["key"]), f"{self.base}/browse/{data['key']}"

    def get_issue(self, key: str) -> dict[str, Any]:
        data = self._call(
            "GET", f"/rest/api/3/issue/{key}", params={"fields": "summary,description,issuetype"}
        )
        fields = data.get("fields", {})
        desc = fields.get("description")
        text = ""
        if isinstance(desc, dict):
            text = "\n".join(
                c.get("text", "")
                for block in desc.get("content", [])
                for c in block.get("content", [])
                if isinstance(c, dict)
            )
        return {
            "key": data["key"],
            "summary": fields.get("summary", ""),
            "description": text,
            "issue_type": (fields.get("issuetype") or {}).get("name", "Story"),
        }
