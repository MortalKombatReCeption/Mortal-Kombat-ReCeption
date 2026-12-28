#!/usr/bin/env python3
"""Make data/transplant_check.json from the headless transplant surveys.

usage: gen_transplant_check.py <specials survey.json> [<fatalities survey.json>]

The surveys (tools/headless/scripts/survey.py, fsurvey.py) give every stock special / fatality of
Deception's fighters 0-29 to a copy of DA Kano and play it in the harness. Result per move
"<fighter>/<function>": status ok (started, no crash), blocked (crashed the game, or uses natives that
only work for the original fighter), warn (did not start in the test, or another problem).
"""
import json
import os
import sys

out = {}
for path in sys.argv[1:]:
    for key, r in json.load(open(path)).items():
        if "blocked" in r:
            out[key] = {"status": "blocked", "note": r["blocked"]}
        elif "crash" in r:
            out[key] = {"status": "blocked", "note": "crashed the game when tested on another fighter (EIP %s)" % r["crash"]}
        elif "error" in r:
            out[key] = {"status": "warn", "note": r["error"]}
        elif r.get("started"):
            out[key] = {"status": "ok"}
        else:
            out[key] = {"status": "warn", "note": "did not start in the test (it may need a distance or a condition)"}
# hara-kiri results (tools/headless/scripts/hkall.sh on a Kreate-A-Fighter fighter, Dec 21) are kept apart
hk = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "harakiri_check.json")
if os.path.exists(hk):
    out.update(json.load(open(hk)))
dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "transplant_check.json")
json.dump(out, open(dst, "w"), indent=0, sort_keys=True)
n = {}
for r in out.values():
    n[r["status"]] = n.get(r["status"], 0) + 1
print(dst, n)
