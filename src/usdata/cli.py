"""Command-line tool: usdata run | trace | health | synth."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config, curate, db, sources, synth, trace


def _conn(cfg_path: str):
    cfg = config.load(cfg_path)
    return cfg, db.connect(Path(cfg["output"]["dir"]) / "usdata.db")


def cmd_run(args) -> int:
    cfg = config.load(args.config)
    try:
        res = curate.run(cfg)
    except (sources.SourceError, config.ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"run      {res.run_id}")
    print(f"status   {res.status}  ({res.message})")
    print(f"records  {res.records}   accepted unique {res.accepted}   quarantined {res.quarantined}")
    if res.version:
        note = "unchanged, reused" if res.reused_version else f"new, {res.new_images} new images"
        print(f"version  {res.version}  ({note})")
    for c in res.check_results:
        if c["status"] != "pass" or c["severity"] == "info":
            print(f"  {c['status'].upper():4}  {c['rule']:30} {c['failed']}/{c['checked']}")
    return 0 if res.status == "succeeded" else 1


def cmd_trace(args) -> int:
    _, conn = _conn(args.config)
    if args.target.startswith("v-"):
        data = trace.trace_version(conn, args.target)
    else:
        try:
            data = trace.trace_image(conn, args.target)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    if data is None:
        print("not found", file=sys.stderr)
        return 1
    print(json.dumps(data, indent=2, default=str))
    return 0


def cmd_health(args) -> int:
    _, conn = _conn(args.config)
    h = trace.health(conn)
    print(json.dumps(h, indent=2, default=str))
    return 0 if h["status"] == "succeeded" else 1


def cmd_synth(args) -> int:
    if args.kind == "busi":
        info = synth.generate_busi_like(args.out, seed=args.seed)
    else:
        info = synth.generate(args.out, seed=args.seed)
    print(f"wrote synthetic ultrasound-style data to {args.out}")
    print(json.dumps(info, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="usdata", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in (
        ("run", cmd_run, "ingest, check, split and version a dataset"),
        ("trace", cmd_trace, "show lineage for an image id, source key or version"),
        ("health", cmd_health, "summarise the latest run (exit 1 if it failed)"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("-c", "--config", required=True)
        if name == "trace":
            p.add_argument("target", help="image id (prefix ok), source key, or version (v-...)")
        p.set_defaults(fn=fn)
    p = sub.add_parser("synth", help="generate synthetic demo data with injected defects")
    p.add_argument("--kind", choices=["folder", "busi"], default="folder")
    p.add_argument("--out", default="demo_input")
    p.add_argument("--seed", type=int, default=7)
    p.set_defaults(fn=cmd_synth)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
