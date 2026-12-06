"""Format source text and case metadata for structured annotation."""

def build_user_message(rec: dict) -> str:
    m = rec["meta"]
    header = [
        f"Case name: {m.get('caseName')}",
        f"Full case name: {m.get('caseNameFull') or ''}",
        f"Court: {m.get('court')} ({m.get('court_id')})",
        f"Date filed: {m.get('dateFiled')}",
        f"Citation(s): {'; '.join(m.get('citation') or [])}",
        f"Docket number: {m.get('docketNumber')}",
        f"Publication status: {m.get('status')}",
        f"CourtListener URL: {m.get('url')}",
    ]
    parts = ["<case_metadata>\n" + "\n".join(header) + "\n</case_metadata>"]
    for i, op in enumerate(rec["opinions"], 1):
        parts.append(
            f'<opinion index="{i}" kind="{op.get("kind")}" type="{op.get("type")}" '
            f'author="{op.get("author_str") or ""}" text_source="{op.get("text_source")}" '
            f'ocr="{op.get("extracted_by_ocr")}">\n{op["text"]}\n</opinion>'
        )
    kinds = {op.get("kind") for op in rec["opinions"]}
    note = "" if kinds - {"main"} else (
        "\nNote: only the main opinion was retrieved; separate opinions, if any, are not included.")
    parts.append("Code this decision according to the schema." + note)
    return "\n\n".join(parts)
