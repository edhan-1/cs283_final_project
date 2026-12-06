"""Search query groups (CourtListener syntax) and local regexes per technology.

Each group has:
  category  - technology category (matches schema.TECH_CATEGORIES)
  tier      - "core" (named in the research scope) or "extended" (borderline;
              tagged so it can be filtered out later)
  terms     - list of CourtListener boolean expressions; each is run as its own query
  context   - "broad" or "strict" evidentiary-context filter ANDed onto each term
              (strict for technologies that mostly show up in suppression/
              investigative opinions), or None for rare terms
  regex     - local regex used after download to find mentions in full text
  regex_context - (optional) words the regex requires near a term, mirroring an
              AND inside the query; used only by check_regex_alignment()
"""
import re

# Evidentiary context filters (ANDed onto tech terms).
CONTEXT = {
    "broad": (
        '(admissib* OR inadmissib* OR Daubert OR Frye OR "Rule 702" OR '
        '"general acceptance" OR expert OR testif* OR "in limine" OR reliab*)'
    ),
    "strict": (
        '(admissib* OR inadmissib* OR Daubert OR Frye OR "Rule 702" OR '
        '"general acceptance" OR "expert testimony" OR "expert witness" OR '
        '"in limine" OR "Confrontation Clause")'
    ),
}

QUERY_GROUPS = {
    "pgs": {
        "category": "probabilistic_genotyping",
        "tier": "core",
        "terms": ['(TrueAllele OR STRmix OR "probabilistic genotyping" OR Cybergenetics)'],
        "context": "broad",
        "regex": r"true\s?allele|strmix|probabilistic\s+genotyp|cybergenetics",
    },
    "pgs_other": {
        "category": "probabilistic_genotyping",
        "tier": "extended",
        "terms": ['("Forensic Statistical Tool" OR LRmix OR "Lab Retriever" OR EuroForMix '
                  'OR likeLTD OR DNAStatistX OR "DNA View" OR "likelihood ratio software")'],
        "context": "broad",
        "regex": r"forensic\s+statistical\s+tool|(?-i:\bFST\b)|lrmix|lab\s?retriever|euroformix|likeltd|dnastatistx|dna\s?view|likelihood\s+ratio\s+software",
    },
    "gunshot": {
        "category": "gunshot_detection",
        "tier": "core",
        "terms": ['(ShotSpotter OR SoundThinking OR "gunshot detection" OR '
                  '"acoustic gunshot" OR "gunshot location system")'],
        "context": "strict",
        "regex": r"shot\s?spotter|soundthinking|gunshot\s+(detection|location)|acoustic\s+gunshot",
    },
    "facial": {
        "category": "facial_recognition",
        "tier": "core",
        "terms": ['("facial recognition" OR "face recognition" OR Clearview OR '
                  '"facial comparison software" OR "facial identification software")'],
        "context": "strict",
        "regex": r"facial\s+recognition|face\s+recognition|clearview|facial\s+(comparison|identification)\s+software",
    },
    "video_ai": {
        "category": "ai_video_image_enhancement",
        "tier": "core",
        "terms": [
            '(("artificial intelligence" OR "machine learning" OR "deep learning" OR '
            '"AI-enhanced" OR "AI enhanced" OR Topaz) AND (video OR footage OR '
            'photograph* OR image*) AND (enhanc* OR upscal* OR sharpen*))'
        ],
        "context": "strict",
        "regex_context": "video enhancement",
        "regex": r"ai[- ]enhanc|topaz|(artificial\s+intelligence|machine\s+learning|deep\s+learning).{0,300}(enhanc|upscal|sharpen)|(enhanc|upscal|sharpen).{0,300}(artificial\s+intelligence|machine\s+learning|deep\s+learning)",
    },
    "cybercheck": {
        "category": "cybercheck",
        "tier": "core",
        "terms": ['(Cybercheck OR "Cyber Check" OR "Adam Mosher")'],
        "context": None,
        "regex": r"cyber\s?check|mosher",
    },
    "ballistic_3d": {
        "category": "ballistic_imaging_3d",
        "tier": "core",
        "terms": [
            '(Evofinder OR TopMatch OR "Integrated Ballistic Identification System" OR '
            'IBIS OR NIBIN OR "virtual comparison microscopy" OR "Cadre Forensics" OR '
            '"Forensic Technology" OR "BulletTrax" OR "BrassTrax")',
            # Bare "3D" matches citations like "F.3d" (≈6,000 false hits), so use
            # phrases only.
            '(("three-dimensional" OR "3D imaging" OR "3D scan" OR "3D scanning" OR '
            '"3D scanner" OR "3D topography" OR "3D microscopy" OR "3-D imaging") AND '
            '(cartridge OR toolmark OR "tool mark" OR firearm))',
        ],
        "context": "strict",
        "regex_context": "imaging",
        "regex": r"evofinder|topmatch|(?-i:\bIBIS\b)|(?-i:\bNIBIN\b)|integrated\s+ballistic\s+identification|virtual\s+comparison\s+microscop|cadre\s+forensics|(?-i:Forensic\s+Technology)|bullet\s?trax|brass\s?trax|(3-?D|three-dimensional).{0,80}(imag|scan|topograph|microscop)",
    },
    "cell_site": {
        "category": "cell_site_location_modeling",
        "tier": "extended",
        "terms": ['("Cellular Analysis Survey Team" OR CellHawk OR "drive test" OR '
                  '"cell site analysis software" OR "propagation model*")'],
        "context": "strict",
        "regex": r"cellular\s+analysis\s+survey\s+team|(?-i:\bCAST\b)|cell\s?hawk|drive\s+test|cell\s+site\s+analysis\s+software|propagation\s+model",
    },
    "voice_gait_alpr": {
        "category": "other_biometric_recognition",
        "tier": "extended",
        "terms": ['("speaker recognition" OR "voice recognition" OR "voice identification software" '
                  'OR "speaker identification software" OR "gait analysis" OR "gait recognition" '
                  'OR "automated license plate" OR "license plate reader" OR ALPR OR "Flock Safety")'],
        "context": "strict",
        "regex": r"speaker\s+(recognition|identification)|voice\s+(recognition|identification)|gait\s+(analysis|recognition)|license\s+plate\s+reader|automated\s+license\s+plate|(?-i:\bALPR\b)|flock\s+safety",
    },
    "generic_ai": {
        "category": "generic_ai_ml",
        "tier": "extended",
        "terms": ['("artificial intelligence" OR "machine learning" OR "neural network" OR '
                  '"deep learning" OR "proprietary algorithm" OR "Rule 707")'],
        "context": "strict",
        "regex": r"artificial\s+intelligence|machine\s+learning|neural\s+network|deep\s+learning|proprietary\s+algorithm|rule\s+707",
    },
}

DATE_CLAUSE_TMPL = "dateFiled:[{start} TO {end}]"

# Bare-word query terms that are deliberately NOT required in the local regex
# because they only appear inside AND-clauses as context (e.g. "video").
_CONTEXT_ONLY = {"video", "footage", "photograph*", "image*", "enhanc*", "upscal*", "sharpen*",
                 "cartridge", "toolmark", "tool mark", "firearm", "3D", "3-D"}


def _term_atoms(term: str) -> list[str]:
    """Quoted phrases and bare words in a CourtListener boolean expression."""
    phrases = re.findall(r'"([^"]+)"', term)
    rest = re.sub(r'"[^"]+"', " ", term)
    words = [w for w in re.findall(r"[A-Za-z][\w*-]*", rest) if w not in ("AND", "OR", "NOT")]
    return phrases + words


def check_regex_alignment() -> list[str]:
    """Every technology term in a group's queries must be matched by its regex.

    Used after download to auto-skip decisions with no technology term, so a
    term missing from the regex would silently drop true hits.
    """
    problems = []
    for gid, g in QUERY_GROUPS.items():
        rx = re.compile(g["regex"], re.I)
        for term in g["terms"]:
            for atom in _term_atoms(term):
                if atom in _CONTEXT_ONLY:
                    continue
                sample = atom.replace("*", "s")
                if g.get("regex_context"):
                    sample = f"{sample} {g['regex_context']}"
                if not rx.search(sample):
                    problems.append(f"{gid}: query term {atom!r} not matched by regex")
    return problems


def build_queries(groups: list[str] | None, start: str, end: str) -> list[dict]:
    """Expand groups into concrete query dicts: {qid, group, q}."""
    out = []
    for gid, g in QUERY_GROUPS.items():
        if groups and gid not in groups:
            continue
        for i, term in enumerate(g["terms"]):
            parts = [term]
            if g["context"]:
                parts.append(CONTEXT[g["context"]])
            parts.append(DATE_CLAUSE_TMPL.format(start=start, end=end))
            out.append({"qid": f"{gid}#{i}", "group": gid, "q": " AND ".join(parts)})
    return out
