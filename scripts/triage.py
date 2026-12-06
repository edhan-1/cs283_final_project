#!/usr/bin/env python3
"""Fast triage of a downloaded decision without reading all of it.

Use for documents too long to read in full (next_batch.py holds anything over
400k characters) or to size up a decision before reading. Writes the full text
to data/to_code/<id>.txt (so line numbers can be used with targeted reads) and a
report to data/triage/<id>.md with:

  - document type signals: court opinion vs. filing/record/brief/appendix
  - criminal vs. civil signals (caption, docket number, vocabulary)
  - admissibility vocabulary counts (Daubert, Frye, Rule 702, in limine...)
  - every technology-term hit with surrounding context, its line number in the
    text file, and whether admissibility vocabulary appears nearby
  - a heading map (Roman-numeral / lettered / all-caps headings) with line numbers

  python -m scripts.triage 10619795                # report to data/triage/10619795.md
  python -m scripts.triage 10619795 --window 400   # wider context around each hit
  python -m scripts.triage --all-held              # triage everything next_batch.py holds back
  python -m scripts.triage --summary               # noise screen for every queued, uncoded file
"""
from __future__ import annotations

import argparse
import bisect
import re

from src.common import DATA, EXTRACTIONS_DIR, OPINIONS_DIR, read_json
from src.opinion_input import build_user_message
from scripts.fetch import TECH_REGEX

TO_CODE = DATA / "to_code"
TRIAGE = DATA / "triage"

OPINION_SIGNS = re.compile(
    r"\bopinion of the court\b|\bdelivered the (?:opinion|judgment)\b|\bper curiam\b|"
    r"\bwe (?:affirm|reverse|vacate|remand|hold|conclude)\b|\bit is (?:so )?ordered\b|"
    r"\b(?:affirmed|reversed|vacated)\.?\s*$|\bmemorandum (?:opinion|and order)\b", re.I | re.M)
FILING_SIGNS = re.compile(
    r"\b(?:sworn )?(?:mandamus )?record\b|\bappendix\b|\bbrief (?:of|for) (?:appellant|appellee|petitioner|respondent)\b|"
    r"\btable of contents\b|\bindex of (?:authorities|exhibits)\b|\bexhibit [a-z0-9]+\b|\brelators?\b|"
    r"\bpetition for (?:writ|review)\b|\bcertificate of (?:service|compliance)\b|\bstate bar no\b", re.I)
CRIMINAL_SIGNS = re.compile(
    r"\bdefendant-appellant\b|\bconvict(?:ed|ion)\b|\bindictment\b|\bsentenc(?:e|ed|ing)\b|\bprosecut(?:or|ion)\b|"
    r"\bjury (?:found|convicted|verdict)\b|\bguilty\b|\bmiranda\b", re.I)
CIVIL_SIGNS = re.compile(
    r"\bplaintiffs?\b|\bclass action\b|\bdamages\b|\bsummary judgment\b|\bbreach of contract\b|"
    r"\bdeceptive trade practices\b|\bconsumer protection\b|\binjunctive relief\b|\brelators?\b", re.I)
ADMISSIBILITY = re.compile(
    r"\bdaubert\b|\bfrye\b|\brule 702\b|\bgeneral acceptance\b|\badmissib\w*|\binadmissib\w*|"
    r"\bin limine\b|\bexpert (?:testimony|witness)\b|\bconfrontation clause\b|\brule 707\b", re.I)
HEADING = re.compile(r"^\s{0,12}(?:[IVXL]{1,6}\.|[A-H]\.|\d{1,2}\.|[A-Z][A-Z ,'’&-]{6,80})\s*$")


def line_index(text: str) -> list[int]:
    return [0] + [m.end() for m in re.finditer("\n", text)]


def triage(cid: str, window: int = 250, max_hits: int = 60) -> str:
    rec = read_json(OPINIONS_DIR / f"{cid}.json", None)
    if rec is None:
        raise SystemExit(f"No downloaded opinion for {cid}")
    m = rec["meta"]
    doc = build_user_message(rec)
    TO_CODE.mkdir(parents=True, exist_ok=True)
    txt_path = TO_CODE / f"{cid}.txt"
    txt_path.write_text(doc)
    starts = line_index(doc)
    lineno = lambda pos: bisect.bisect_right(starts, pos)  # noqa: E731
    n = len(doc)
    head = doc[: min(n, 30_000)]

    out = [f"# Triage: {m.get('caseName')} ({cid})", "",
           f"- Court: {m.get('court')} ({m.get('court_id')}), filed {m.get('dateFiled')}, docket {m.get('docketNumber')}",
           f"- Size: {n:,} chars (~{n // 4:,} tokens), {len(starts):,} lines in `{txt_path}`",
           f"- Text source: {', '.join(sorted({str(o.get('text_source')) for o in rec['opinions']}))}; "
           f"OCR: {', '.join(sorted({str(o.get('extracted_by_ocr')) for o in rec['opinions']}))}",
           f"- Search groups: {', '.join(m.get('matched_groups', []))}; prior status: "
           f"{read_json(EXTRACTIONS_DIR / f'{cid}.json', {}).get('status', 'uncoded')}", ""]

    def count(rx, s):
        return len(rx.findall(s))
    docket = m.get("docketNumber") or ""
    out += ["## Document type and case type signals", "",
            "| signal | first 30k chars | whole document |", "|---|---:|---:|"]
    for name, rx in (("opinion language", OPINION_SIGNS), ("filing/record language", FILING_SIGNS),
                     ("criminal vocabulary", CRIMINAL_SIGNS), ("civil vocabulary", CIVIL_SIGNS),
                     ("admissibility vocabulary", ADMISSIBILITY)):
        out.append(f"| {name} | {count(rx, head)} | {count(rx, doc)} |")
    cues = []
    if re.search(r"-CV\b|\bCV-|\bcivil\b", docket, re.I):
        cues.append("docket number marks a CIVIL case")
    if re.search(r"-CR\b|\bCR-|\bcr\b|\bKA\b", docket, re.I):
        cues.append("docket number marks a CRIMINAL case")
    if count(FILING_SIGNS, head) > count(OPINION_SIGNS, head) * 2 and count(FILING_SIGNS, head) >= 3:
        cues.append("opening pages read like a FILING or RECORD, not a court opinion")
    out += [""] + [f"- **{c}**" for c in cues] + [""]

    hits = []
    for gid, rx in TECH_REGEX.items():
        hits += [(mm.start(), mm.end(), gid, mm.group(0)) for mm in rx.finditer(doc)]
    hits.sort()
    by_group: dict[str, int] = {}
    for _, _, g, _ in hits:
        by_group[g] = by_group.get(g, 0) + 1
    out += ["## Technology hits", "", f"Total {len(hits)}: {by_group or 'none'}", ""]
    shown, last_end = 0, -1
    for s, e, gid, term in hits:
        if s < last_end:
            continue
        a, b = max(0, s - window), min(n, e + window)
        ctx = doc[a:b]
        near = sorted({x.lower() for x in ADMISSIBILITY.findall(doc[max(0, s - 1500): e + 1500])})
        snippet = re.sub(r"\s+", " ", ctx).strip()
        out += [f"**L{lineno(s)}** [{gid}: `{term}`] admissibility terms within 1,500 chars: "
                f"{', '.join(near) if near else '—'}", "", f"> …{snippet}…", ""]
        last_end, shown = b, shown + 1
        if shown >= max_hits:
            out.append(f"_(stopped after {max_hits} passages; use --max-hits to show more)_")
            break

    heads = [(i + 1, ln.strip()) for i, ln in enumerate(doc.splitlines()) if HEADING.match(ln) and len(ln.strip()) > 1]
    out += ["## Heading map", ""]
    out += [f"- L{i}: {h[:90]}" for i, h in heads[:150]] or ["- (no headings detected)"]
    if len(heads) > 150:
        out.append(f"- … {len(heads) - 150} more")
    TRIAGE.mkdir(parents=True, exist_ok=True)
    rpath = TRIAGE / f"{cid}.md"
    rpath.write_text("\n".join(out) + "\n")
    return str(rpath)


# Noise-pass screen: a decision is "likely noise" only if it has few technology
# hits, none of them with admissibility vocabulary nearby, and none of them in
# a core group with a product name the court discusses repeatedly.
NOISE_MAX_HITS = 3
NEAR = 1500
NEVER_NOISE = {"pgs", "pgs_other", "cybercheck", "video_ai"}


def screen(cid: str) -> dict:
    rec = read_json(OPINIONS_DIR / f"{cid}.json", {})
    doc = "\n".join(o.get("text") or "" for o in rec.get("opinions", []))
    hits = [(mm.start(), gid, mm.group(0)) for gid, rx in TECH_REGEX.items() for mm in rx.finditer(doc)]
    near = [h for h in hits if ADMISSIBILITY.search(doc[max(0, h[0] - NEAR): h[0] + NEAR])]
    # A probabilistic-genotyping, Cybercheck or AI-video hit is rarely incidental in a
    # criminal opinion (People v. Watson, 10011969, had 2 hits and was in scope).
    strong = [h for h in hits if h[1] in NEVER_NOISE]
    verdict = ("likely noise" if hits and len(hits) <= NOISE_MAX_HITS and not near and not strong
               else "FULL READ")
    if not hits:
        verdict = "no hits"
    return {"cid": cid, "case": rec.get("meta", {}).get("caseName", ""), "chars": len(doc),
            "hits": len(hits), "near_admissibility": len(near),
            "terms": sorted({f"{g}:{t.lower()}" for _, g, t in hits}), "verdict": verdict}


def held_ids(max_chars: int = 400_000) -> list[str]:
    ids = []
    for p in OPINIONS_DIR.glob("*.json"):
        if (EXTRACTIONS_DIR / p.name).exists():
            continue
        rec = read_json(p, {})
        if sum(len(o.get("text") or "") for o in rec.get("opinions", [])) > max_chars:
            ids.append(p.stem)
    return ids


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cluster_ids", nargs="*")
    ap.add_argument("--window", type=int, default=250, help="chars of context on each side of a hit")
    ap.add_argument("--max-hits", type=int, default=60)
    ap.add_argument("--all-held", action="store_true", help="triage every decision next_batch.py holds back")
    ap.add_argument("--summary", action="store_true",
                    help="one-line noise screen per decision instead of full reports "
                         "(with no ids: every queued file in data/to_code/ that is not yet coded)")
    args = ap.parse_args()
    if args.summary:
        ids = args.cluster_ids or sorted(p.stem for p in TO_CODE.glob("*.txt")
                                         if not (EXTRACTIONS_DIR / f"{p.stem}.json").exists())
        rows = sorted((screen(c) for c in ids), key=lambda r: (r["verdict"] != "likely noise", r["hits"]))
        for r in rows:
            print(f"{r['verdict']:<13} {r['cid']:>10}  hits={r['hits']:<3} near_adm={r['near_admissibility']:<3} "
                  f"{r['case'][:45]:<45} {', '.join(r['terms'])[:80]}")
        raise SystemExit(0)
    ids = args.cluster_ids + (held_ids() if args.all_held else [])
    if not ids:
        ap.error("give cluster ids or --all-held")
    for cid in ids:
        print(f"{cid}: report -> {triage(cid, args.window, args.max_hits)}")
