#!/usr/bin/env python3
"""Check your token and the API shape before a real run. Costs 2 CourtListener requests.

Prints: whether auth works, the search result fields, rate-limit headers the
server returns, and the opinion fields available (via OPTIONS).
"""
import json

from src.common import CourtListener

cl = CourtListener()
print("Local budget log:", cl.budget())

body = cl.get("search/", {"type": "o", "q": "TrueAllele AND Daubert", "highlight": "on"}, use_cache=False)
print("\nSearch OK. count =", body.get("count"), "| next page:", bool(body.get("next")))
if body.get("results"):
    r = body["results"][0]
    print("Result fields:", sorted(r.keys()))
    print("Opinion sub-fields:", sorted(r["opinions"][0].keys()) if r.get("opinions") else None)
    print("Example:", r.get("caseName"), r.get("court_id"), r.get("dateFiled"),
          [o.get("type") for o in r.get("opinions", [])])
rl = {k: v for k, v in cl.last_headers.items() if "rate" in k.lower() or "limit" in k.lower() or k.lower() == "retry-after"}
print("Rate-limit headers:", rl or "(none returned)")

opt = cl.get("opinions/", method="OPTIONS")
fields = opt.get("actions", {}).get("POST", {}) or {}
print("\nOpinion fields:", sorted(fields.keys()) if fields else "(not listed)")
print("Opinion filters:", sorted((opt.get("filters") or {}).keys())[:40])
print("\nBudget after:", cl.budget())
