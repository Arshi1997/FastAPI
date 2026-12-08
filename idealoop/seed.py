"""Load the 8 fictional sample ideas.

    python -m idealoop.seed           # load ideas only (no model calls)
    python -m idealoop.seed --ai      # also run evaluate + overlap playbooks on each (~24 model calls)
    python -m idealoop.seed --reset   # wipe the IdeaLoop tables first
"""
import argparse
import json

from . import services as s
from .config import HERE
from .db import Base, Idea, engine, init_db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.reset:
        Base.metadata.drop_all(engine)
    init_db()
    ideas = json.loads((HERE / "data" / "sample_ideas.json").read_text(encoding="utf-8"))
    for d in ideas:
        with s.session() as db:
            if db.get(Idea, d["id"]):
                print(f"skip {d['id']} (exists)")
                continue
            # Fictional submitter labels only - no real employee data.
            s.submit_idea(db, d, submitter=f"{d['department'].lower()}-submitter", run_ai=False, idea_id=d["id"])
    if args.ai:
        for d in ideas:
            with s.session() as db:
                ev = s.evaluate_and_save(db, d["id"], trigger="submitted", actor="ai")
                print(f"{d['id']}  overall {ev.overall:.2f}  {ev.recommendation}")
        for d in ideas:
            with s.session() as db:
                r = s.detect_and_save(db, d["id"], actor="ai")
                linked = [f"{p['id']}:{p['relation']}" for p in r["pairs"]]
                print(f"{d['id']}  overlaps {linked}  proposal={bool(r['merge_proposal'])}")
    print("seeded")


if __name__ == "__main__":
    main()
