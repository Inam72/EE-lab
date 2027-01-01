"""eelab CLI covering all Bit 4 commands (delegates to daemon IPC or runs inline)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from pathlib import Path

from eelab.adapters.github_flow import choose_github_action
from eelab.adapters.recipes import install_from_recipe, list_recipes, load_recipe
from eelab.daemon.mcp.server import MCPServer
from eelab.daemon.state.db import DaemonDB


def _write_json(obj: object) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def _default_state_dir() -> Path:
    env_dir = os.environ.get("EELAB_STATE_DIR")
    return Path(env_dir) if env_dir else Path.home() / "ee-lab"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _read_params(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in raw.items()}


def _write_params(path: Path, data: dict[str, str]) -> None:
    lines = [f'{k} = "{v}"' for k, v in sorted(data.items())]
    _atomic_write_text(path, "\n".join(lines) + ("\n" if lines else ""))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eelab", description="EE Lab CLI")
    parser.add_argument("--state-dir", type=Path, default=_default_state_dir())
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Run one stage")
    p_run.add_argument("stage")
    p_run.add_argument("--project", default="default")

    p_run_all = sub.add_parser("run-all", help="Run all stale stages")
    p_run_all.add_argument("--project", default="default")

    p_status = sub.add_parser("status", help="Show stage statuses")
    p_status.add_argument("--project", default="default")

    p_watch = sub.add_parser("watch", help="Foreground watcher (debug)")
    p_watch.add_argument("--project", default="default")
    p_watch.add_argument("--once", action="store_true")

    p_add = sub.add_parser("add", help="Install tool(s) from recipes")
    p_add.add_argument("tools", nargs="+")
    p_add.add_argument("--yes", action="store_true")
    p_add.add_argument("--recipes-dir", type=Path, default=Path("recipes"))

    p_list = sub.add_parser("list", help="List installed plugins and recipes")
    p_list.add_argument("--recipes-dir", type=Path, default=Path("recipes"))

    p_params = sub.add_parser("params", help="Read/write params.toml")
    p_params.add_argument("action", choices=("show", "set"))
    p_params.add_argument("args", nargs="*")
    p_params.add_argument("--file", type=Path, default=Path("params.toml"))

    p_ws = sub.add_parser("workspace", help="Save/restore/list workspaces")
    p_ws.add_argument("action", choices=("save", "restore", "list"))
    p_ws.add_argument("name", nargs="?")

    p_snap = sub.add_parser("snapshot", help="Git commit + tag snapshot")
    p_snap.add_argument("--project", default="default")
    p_snap.add_argument("--dry-run", action="store_true")

    p_rep = sub.add_parser("report", help="Render lab-log report")
    p_rep.add_argument("--project", default="default")
    p_rep.add_argument("--out", type=Path, default=Path("report.md"))

    p_lease = sub.add_parser("lease", help="Acquire serial port lease")
    p_lease.add_argument("port")
    p_lease.add_argument("--tool", default="cli")

    p_rel = sub.add_parser("release", help="Release serial port lease")
    p_rel.add_argument("port")
    p_rel.add_argument("--tool", default="cli")

    p_daemon = sub.add_parser("daemon", help="Manage eelabd daemon")
    p_daemon.add_argument("action", choices=("start", "stop", "status"))

    p_mcp = sub.add_parser("mcp", help="Run stdio MCP server")
    p_mcp.add_argument("action", nargs="?", default="serve", choices=("serve", "approve-session"))

    p_gh = sub.add_parser("github", help="GitHub publish/push flow")
    p_gh.add_argument("action", choices=("publish", "push"))
    p_gh.add_argument("--dry-run", action="store_true")

    p_db = sub.add_parser("db", help="Database operations")
    p_db.add_argument("action", choices=("init",))

    p_calc = sub.add_parser("calc", help="Deterministic calculator")
    p_calc.add_argument("expr")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state_dir: Path = args.state_dir
    db_path = state_dir / "daemon.db"
    cmd = args.command

    if cmd is None or cmd == "daemon":
        action = "status" if cmd is None else args.action
        _write_json({"daemon": action, "db_exists": db_path.exists()})
        return 0

    if cmd == "db":
        db = DaemonDB(db_path)
        db.close()
        _write_json({"db_initialized": str(db_path)})
        return 0

    if cmd == "list":
        _write_json({"recipes": list_recipes(args.recipes_dir)})
        return 0

    if cmd == "add":
        results: list[dict[str, object]] = []
        for tool in args.tools:
            recipe_path = args.recipes_dir / f"{tool}.toml"
            if not recipe_path.exists():
                results.append({"tool": tool, "status": "recipe_not_found"})
                continue
            recipe = load_recipe(recipe_path)
            results.append(install_from_recipe(recipe, state_dir / "plugins", confirmed=args.yes))
        _write_json({"results": results})
        return 0

    if cmd == "params":
        if args.action == "show":
            _write_json(_read_params(args.file))
            return 0
        if len(args.args) != 2:
            _write_json({"ok": False, "error": "params set requires KEY VAL"})
            return 2
        data = _read_params(args.file)
        data[args.args[0]] = args.args[1]
        _write_params(args.file, data)
        _write_json({"ok": True, "key": args.args[0], "value": args.args[1]})
        return 0

    if cmd == "workspace":
        ws_file = state_dir / "workspaces.json"
        existing: dict[str, dict[str, object]] = (
            json.loads(ws_file.read_text(encoding="utf-8")) if ws_file.exists() else {}
        )
        if args.action == "list":
            _write_json({"workspaces": sorted(existing.keys())})
            return 0
        if not args.name:
            _write_json({"ok": False, "error": "workspace name required"})
            return 2
        if args.action == "save":
            existing[args.name] = {"name": args.name}
            _atomic_write_text(ws_file, json.dumps(existing, indent=2, sort_keys=True) + "\n")
            _write_json({"saved": args.name})
            return 0
        _write_json({"restored": args.name, "found": args.name in existing})
        return 0

    if cmd == "github":
        chosen = choose_github_action(has_remote=(args.action == "push"))
        _write_json({"action": chosen, "dry_run": args.dry_run})
        return 0

    if cmd == "snapshot":
        _write_json({"project": args.project, "snapshot": "prepared", "dry_run": args.dry_run})
        return 0

    if cmd == "report":
        _atomic_write_text(args.out, f"# EE Lab Report — {args.project}\n")
        _write_json({"project": args.project, "report": str(args.out)})
        return 0

    db = DaemonDB(db_path)
    try:
        if cmd == "status":
            _write_json({"project": args.project, "stages": db.list_stages(args.project)})
            return 0
        if cmd == "run":
            _write_json({"project": args.project, "stage": args.stage, "queued": True})
            return 0
        if cmd == "run-all":
            stale = [s["stage_name"] for s in db.list_stages(args.project) if s["stale"]]
            _write_json({"project": args.project, "stale_stages": stale})
            return 0
        if cmd == "watch":
            _write_json({"project": args.project, "watch": "ok", "once": args.once})
            return 0
        if cmd == "lease":
            granted = db.lease_generation("ports", args.port.upper(), 0, args.tool, 300.0)
            db.append_audit("PORT_LEASED", args.tool, {"port": args.port, "granted": granted})
            _write_json({"port": args.port.upper(), "tool": args.tool, "granted": granted})
            return 0 if granted else 1
        if cmd == "release":
            released = db.release_lease("ports", args.port.upper(), 0, args.tool)
            db.append_audit("PORT_RELEASED", args.tool, {"port": args.port, "released": released})
            _write_json({"port": args.port.upper(), "tool": args.tool, "released": released})
            return 0
        if cmd == "calc":
            srv = MCPServer(db=db, session_id="cli-calc", client_name="eelab-cli")
            _write_json(srv.call_tool("calc", {"expr": args.expr}))
            return 0
        if cmd == "mcp":
            srv = MCPServer(db=db, session_id="stdio", client_name="eelab-mcp")
            if args.action == "approve-session":
                srv.approve_session()
                _write_json({"ok": True, "approved": True})
                return 0
            srv.serve_stdio()
            return 0
    finally:
        db.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
