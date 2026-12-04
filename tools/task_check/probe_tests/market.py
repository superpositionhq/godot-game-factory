"""The scene composition measures' acceptance (the Lab's game grader 1.52.0, docs/scene-composition.md): the market
square (project/game/market.gd) played in each layout, every measure read as the checker reads it (tasks.measure,
probes.reduce) and held to its line. The reference layout and the second, built otherwise with the same composition,
pass every line; each fake fails the line named for it.

    python tools/task_check/probe_tests/market.py   # writes plays/market.json and plays/market_drawn.json"""

import json
from pathlib import Path

from task_check import probes, tasks

HERE = Path(__file__).resolve().parent
EYE = [0, 1.7, 0]
# through the gate and down the road, as a player comes in: the tower must greet them there
GATE_VIEW = [{"t": 0.5, "teleport_to": {"tag": "gate"}, "distance": 1.5, "offset": [0, 0, 0],
              "face": {"xyz": [0, 1.7, 0]}}]
# (name, measure, op, line): the checks of the worked example in docs/scene-composition.md, their lines set from the
# reference's and the start's readings
LINES = [
    ("tower_framed", {"probe": "frame", "select": {"tag": "watchtower"}, "field": "on_screen", "window": [1, 3],
                      "agg": "min"}, ">=", 0.9),
    ("tower_seen_from_gate", {"probe": "sight", "from": {"object": {"tag": "gate"}, "offset": EYE},
                              "to": {"tag": "watchtower"}, "field": "clear", "agg": "min"}, ">=", 0.4),
    ("tower_hidden_from_tavern", {"probe": "sight", "from": {"object": {"tag": "tavern_hearth"}, "offset": EYE},
                                  "to": {"tag": "watchtower"}, "field": "clear", "agg": "max"}, "<=", 0.2),
    ("stalls_off_the_road", {"probe": "clearance", "select": {"tag": "stall"}, "to": {"tag": "road"},
                             "field": "distance", "of": "min", "agg": "min"}, ">=", 0.75),
    ("props_never_sunk", {"probe": "overlap", "select": {"tag": "prop"}, "depth": 0.05, "field": "pairs",
                          "agg": "max"}, "==", 0),
    ("lamps_evenly_spaced", {"probe": "spacing", "select": {"tag": "street_lamp"}, "field": "nn_spread",
                             "at": [2]}, "<=", 0.15),
    ("square_lit", {"probe": "coverage", "box": [-12, -6, 12, 6], "height": 1.0, "grid": 6, "field": "share",
                    "above": 0.02, "at": [2]}, ">=", 0.6),
]
DRAWN = [
    ("tower_whole_in_frame", {"probe": "silhouette", "select": {"tag": "watchtower"}, "field": "inside",
                              "window": [1, 3], "agg": "min"}, ">=", 0.95),
    ("tower_drawn", {"probe": "silhouette", "select": {"tag": "watchtower"}, "field": "drawn", "at": [2]}, "==", 1),
]
# the layout -> the lines it must fail (every other line it must pass, but for a fake's own knock-on)
FAKES = {"out_of_shot": ["tower_framed"], "walled": ["tower_seen_from_gate"],
         "stall_on_road": ["stalls_off_the_road"], "crates_sunk": ["props_never_sunk"],
         "lamps_bunched": ["lamps_evenly_spaced"], "dark": ["square_lit"], "cut": ["tower_whole_in_frame"]}
LAYOUTS = ["reference", "second", *FAKES]


def spec(lines, seconds=4):
    found = {}
    for _, m, _, _ in lines:
        for q in probes.all_needs(tasks.measure(m)):
            qid = probes.query_id(q)
            entry = found.setdefault(qid, {"id": qid, **{k: v for k, v in q.items() if k != "fields"}})
            if "fields" in q:
                entry["fields"] = sorted(set(entry.get("fields", [])) | set(q["fields"]))
    return {"seconds": seconds, "shots": 0, "every": 0.1, "scene": "res://scenes/Market.tscn", "inputs": GATE_VIEW,
            "queries": [found[k] for k in sorted(found)]}


def readings(found, lines):
    """{line name: (the reading, whether it holds its line)}."""
    out = {}
    for name, m, op, line in lines:
        value = probes.reduce(tasks.measure(m), found["probe"])
        held = value is not None and {">=": value >= line, "<=": value <= line, "==": value == line}[op]
        out[name] = (value, held)
    return out


def check(layout, lines):
    """A probe test's check of one layout (tests.PLAYS)."""
    def run(c, found):
        if found["probe"] is None:
            c.fail("the play wrote no probe.json")
            return
        c.eq("the probe said no error", found["probe"].get("query_errors") or [], [])
        should_fail = FAKES.get(layout, [])
        for name, (value, held) in readings(found, lines).items():
            if name in should_fail:
                c.true(f"{layout}: {name} fails (read {value})", value is not None and not held, value)
            elif layout in ("reference", "second") or name not in sum(FAKES.values(), []):
                c.true(f"{layout}: {name} holds (read {value})", held, value)
            else:
                c.true(f"{layout}: {name} read {value}", True)
    return run


def plays():
    """The probe tests' entries for the market (tests.PLAYS)."""
    out = {}
    for layout in LAYOUTS:
        if layout != "cut":
            out[f"market_{layout}"] = {"check": check(layout, LINES), "spec": "market", "args": ["-layout", layout]}
        if layout in ("reference", "second", "cut"):
            out[f"market_drawn_{layout}"] = {"check": check(layout, DRAWN), "spec": "market_drawn", "rendered": True,
                                             "args": ["-layout", layout]}
    return out


if __name__ == "__main__":
    (HERE / "plays" / "market.json").write_text(json.dumps(spec(LINES), indent=2) + "\n", encoding="utf-8")
    (HERE / "plays" / "market_drawn.json").write_text(json.dumps(spec(DRAWN), indent=2) + "\n", encoding="utf-8")
