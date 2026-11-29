"""CLI entrypoint (`ableton-agent`) for installation, diagnostics, and host config generation."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

from ableton_agent import PLUGIN_NAME, SCRIPT_NAME, __version__
from ableton_agent.audio.capture import AudioCaptureError, list_loopback_devices
from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient
from ableton_agent.config import load_config
from ableton_agent.installer.ableton_paths import resolve_ableton_environment
from ableton_agent.installer.hosts import (
    antigravity_global_plugin_dir,
    check_antigravity_plugin_sync,
    install_antigravity_plugin,
    remove_antigravity_plugin,
    render_multi_host_configs,
)
from ableton_agent.installer.remote_script import (
    check_remote_script_sync,
    deploy_remote_script,
    read_source_script_version,
    remove_remote_script,
)
from ableton_agent.protocol import AbletonError


def _cmd_install(args: argparse.Namespace) -> int:
    env = resolve_ableton_environment(
        explicit_user_library=Path(args.user_library) if args.user_library else None
    )

    install_live = args.all or args.live_only or (not args.antigravity)
    install_agy = args.all or args.antigravity

    if install_live:
        res = deploy_remote_script(env.remote_scripts_dir)
        print(f"[OK] Deployed {SCRIPT_NAME} Remote Script ({res.files_copied} modules)")
        print(f"     User Library ({env.source}): {env.user_library_dir}")
        print(f"     Target: {res.target_dir}")
        if res.backup_dir:
            print(f"     Backup: {res.backup_dir}")
        print(
            "\n     Next step in Ableton Live 12:\n"
            "     1. Restart Ableton Live 12 (if already open).\n"
            "     2. Open Settings -> Link, Tempo & MIDI -> Control Surface.\n"
            f"     3. Select `{SCRIPT_NAME}` (leave Input & Output as `None`)."
        )

    if install_agy:
        dest = install_antigravity_plugin()
        print(f"\n[OK] Installed Antigravity plugin `{PLUGIN_NAME}` -> {dest}")
        print("     It loads automatically in Antigravity (no restart required).")

    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    if not (args.all or args.live_only or args.antigravity):
        print(
            "[ERR] Specify what to uninstall: --live-only, --antigravity, or --all.",
            file=sys.stderr,
        )
        return 2
    env = resolve_ableton_environment(
        explicit_user_library=Path(args.user_library) if args.user_library else None
    )
    if args.all or args.live_only:
        removed = remove_remote_script(env.remote_scripts_dir)
        print(f"[{'OK' if removed else 'SKIP'}] Remote Script removal ({env.remote_scripts_dir / SCRIPT_NAME})")
    if args.all or args.antigravity:
        removed = remove_antigravity_plugin()
        print(f"[{'OK' if removed else 'SKIP'}] Antigravity plugin removal ({antigravity_global_plugin_dir()})")
    return 0


def _cmd_hosts_config(_args: argparse.Namespace) -> int:
    configs = render_multi_host_configs()
    print("=== Claude Desktop (claude_desktop_config.json) ===")
    print(json.dumps(configs["claude_desktop_json"], indent=2))
    print("\n=== Claude Code CLI ===")
    print(configs["claude_code_cli"])
    print("\n=== Codex (~/.codex/config.toml) ===")
    print(configs["codex_toml"])
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config()
    env = resolve_ableton_environment(
        explicit_user_library=Path(args.user_library) if args.user_library else None
    )
    all_ok = True

    print(f"ableton-agent v{__version__} doctor")
    print("=" * 48)

    # 1. Ableton Live 12 installation & User Library
    print(f"[1/5] Ableton Live 12 Prefs : {env.latest_live_version or 'NOT DETECTED'}")
    print(f"      Library.cfg           : {env.library_cfg_path or 'not found'}")
    print(f"      User Library ({env.source}): {env.user_library_dir}")

    # 2. Remote Script sync status
    target_rs = env.remote_scripts_dir / SCRIPT_NAME
    synced, sync_msg = check_remote_script_sync(target_rs)
    status = "OK" if synced else "WARN"
    if not synced:
        all_ok = False
    print(f"[2/5] Remote Script         : [{status}] {sync_msg}")

    # 3. Live TCP handshake & running script version check
    expected_script_ver = read_source_script_version()
    client = AbletonClient(cfg)
    try:
        info = client.handshake()
        running_ver = info.get("script_version")
        ver_note = f", script={running_ver}" if running_ver else ""
        if expected_script_ver and running_ver and str(running_ver) != expected_script_ver:
            all_ok = False
            print(
                f"[3/5] Live TCP ({cfg.host}:{cfg.port}) : [WARN] Connected (Live {info.get('live_version')}, "
                f"running script={running_ver} != source={expected_script_ver}). Restart Ableton Live to load updated script."
            )
        else:
            print(
                f"[3/5] Live TCP ({cfg.host}:{cfg.port}) : [OK] Connected! "
                f"Live {info.get('live_version')}, framework={info.get('framework')}{ver_note}, "
                f"rev={info.get('state_revision')}"
            )
    except AbletonError as exc:
        all_ok = False
        print(f"[3/5] Live TCP ({cfg.host}:{cfg.port}) : [FAIL] {exc.message}")
    finally:
        client.close()

    # 4. Windows WASAPI Loopback audio devices
    try:
        devs = list_loopback_devices()
        default_devs = [d for d in devs if d.is_default]
        if default_devs:
            d0 = default_devs[0]
            print(
                f"[4/5] WASAPI Loopback       : [OK] Default='{d0.name}' "
                f"({d0.sample_rate}Hz, {d0.channels}ch; {len(devs)} loopback endpoints total)"
            )
        elif devs:
            print(f"[4/5] WASAPI Loopback       : [WARN] {len(devs)} loopback devices found, none marked default")
        else:
            all_ok = False
            print("[4/5] WASAPI Loopback       : [FAIL] No WASAPI loopback devices found")
    except AudioCaptureError as exc:
        all_ok = False
        print(f"[4/5] WASAPI Loopback       : [FAIL] {exc}")

    # 5. Antigravity plugin status & sync verification
    agy_dir = antigravity_global_plugin_dir()
    if (agy_dir / "plugin.json").is_file():
        p_synced, p_msg = check_antigravity_plugin_sync(agy_dir)
        if p_synced:
            print(f"[5/5] Antigravity Plugin    : [OK] {p_msg}")
        else:
            all_ok = False
            print(f"[5/5] Antigravity Plugin    : [WARN] {p_msg}")
    else:
        print("[5/5] Antigravity Plugin    : [INFO] Not globally installed (run `ableton-agent install --antigravity` or use workspace .agents/plugins.json)")

    if env.log_txt_path:
        print(f"\nLive Log.txt path           : {env.log_txt_path}")
    print(f"Persistent data dir         : {cfg.data_dir}")
    idx_path = cfg.browser_index_path
    if idx_path.is_file():
        idx_total = BrowserIndexStore(idx_path).stats()["total_items"]
        print(f"Browser index path          : {idx_path} ({idx_total} items)")
    else:
        print(f"Browser index path          : {idx_path} (0 items, not synced yet)")

    return 0 if all_ok else 1


def _cmd_reload_mcp(args: argparse.Namespace) -> int:
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "localhost:5387")
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    server_name = args.server_name
    url = f"http://{addr}/exa.language_server_pb.LanguageServerService/RefreshMcpServers"
    body = json.dumps({"serverName": server_name}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-codeium-csrf-token": csrf,
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5.0) as resp:
            payload = resp.read().decode("utf-8", errors="replace").strip()
            print(f"[OK] Requested Antigravity reload for MCP server `{server_name}` (HTTP {resp.status}).")
            if payload and payload != "{}":
                print(payload)
            return 0
    except Exception as exc:
        print(f"[WARN] Could not contact Antigravity Language Server at {addr}: {exc}")
        print("       Restart the MCP server manually via Antigravity -> Additional Options (...) -> MCP Servers.")
        return 1


def _cmd_serve(_args: argparse.Namespace) -> int:
    from ableton_agent.mcp_server.server import main as serve_main

    serve_main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ableton-agent",
        description="Ableton Live 12.1+ AI Music Producer Agent CLI",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inst = sub.add_parser("install", help="Install Remote Script and/or Antigravity plugin")
    p_inst.add_argument("--live-only", action="store_true", help="Only deploy Live 12 Remote Script")
    p_inst.add_argument("--antigravity", action="store_true", help="Install Antigravity global plugin")
    p_inst.add_argument("--all", action="store_true", help="Install both Live 12 Remote Script and Antigravity plugin")
    p_inst.add_argument("--user-library", type=str, default=None, help="Explicit Ableton User Library path")
    p_inst.set_defaults(func=_cmd_install)

    p_uninst = sub.add_parser("uninstall", help="Remove installed Remote Script and/or Antigravity plugin")
    p_uninst.add_argument("--live-only", action="store_true")
    p_uninst.add_argument("--antigravity", action="store_true")
    p_uninst.add_argument("--all", action="store_true")
    p_uninst.add_argument("--user-library", type=str, default=None)
    p_uninst.set_defaults(func=_cmd_uninstall)

    p_doc = sub.add_parser("doctor", help="Diagnose Live 12 connection, Remote Script, WASAPI loopback, and plugin")
    p_doc.add_argument("--user-library", type=str, default=None)
    p_doc.set_defaults(func=_cmd_doctor)

    p_hosts = sub.add_parser("hosts-config", help="Print MCP config snippets for Claude Desktop, Claude Code, and Codex")
    p_hosts.set_defaults(func=_cmd_hosts_config)

    p_reload = sub.add_parser("reload-mcp", help="Hot-reload the ableton-producer MCP server inside Antigravity")
    p_reload.add_argument(
        "--server-name",
        type=str,
        default=f"{PLUGIN_NAME}_ableton-producer-daw",
        help="Namespaced Antigravity MCP server name",
    )
    p_reload.set_defaults(func=_cmd_reload_mcp)

    p_serve = sub.add_parser("serve", help="Run the FastMCP stdio server directly")
    p_serve.set_defaults(func=_cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
