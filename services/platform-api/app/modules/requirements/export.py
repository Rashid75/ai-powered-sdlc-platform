"""Structured export of a requirement snapshot (for handoff, spec-driven development)."""

from typing import Any

TYPE_TITLES = {
    "business_rule": "Business rules",
    "functional_requirement": "Functional requirements",
    "user_story": "User stories",
    "nfr": "Non-functional requirements",
    "constraint": "Constraints",
    "edge_case": "Edge cases",
    "assumption": "Assumptions",
}


def to_markdown(snapshot: dict[str, Any], version_label: str, status: str) -> str:
    req = snapshot["requirement"]
    items = snapshot.get("items", [])
    lines = [
        f"# {req['key']} — {req['title']}",
        "",
        f"- Version: v{version_label} ({status})",
        f"- Type: {req['requirement_type']}",
        f"- Template: {req['template']['code']} v{req['template']['version']}",
        f"- Priority: {req['priority']}",
        "",
        "## Description",
        "",
        req["description"],
        "",
    ]
    if req.get("business_objective"):
        lines += ["## Business objective", "", req["business_objective"], ""]
    criteria: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if item["type"] == "acceptance_criterion" and item.get("parent"):
            criteria.setdefault(item["parent"], []).append(item)
    for item_type, title in TYPE_TITLES.items():
        group = [i for i in items if i["type"] == item_type]
        if not group:
            continue
        lines += [f"## {title}", ""]
        for item in group:
            body = item.get("body", {})
            if item_type == "user_story":
                lines.append(f"### {item['key']} — {item['title']}")
                lines.append(
                    f"As a {body.get('as_a', '')}, I want {body.get('i_want', '')}, "
                    f"so that {body.get('so_that', '')}."
                )
                for ac in criteria.get(item["key"], []):
                    b = ac.get("body", {})
                    lines.append(
                        f"- **{ac['key']}** Given {b.get('given', '')}, when {b.get('when', '')}, "
                        f"then {b.get('then', '')}."
                    )
                lines.append("")
            elif item_type == "nfr":
                lines.append(
                    f"- **{item['key']}** [{body.get('category', '')}] {item['title']} — "
                    f"target: {body.get('target', '')}"
                )
            else:
                detail = body.get("detail") or body.get("scenario") or ""
                suffix = f" — {detail}" if detail else ""
                lines.append(f"- **{item['key']}** {item['title']}{suffix}")
        lines.append("")
    if snapshot.get("trace_links"):
        lines += ["## Trace links", ""]
        for link in snapshot["trace_links"]:
            lines.append(f"- {link['from']} {link['type']} {link['to']} ({link['kind']})")
        lines.append("")
    return "\n".join(lines)
