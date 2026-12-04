"""Guided Test session: checks, record, save, score, results, in one menu.

    uv run --extra scout --extra wizard python -m gateway.wizard     # make wizard
    uv run python -m gateway.wizard status                           # make status

The menu moves with the arrow keys and runs a step with Enter. It always
offers the next step first (worked out from the folders on disk by
`gateway.session_flow`), and shows the equivalent command for every step it
runs, so nothing it does is hidden from a manual run.

`status` needs no extra packages: it prints where the session stands, what
to do next and the exact PowerShell lines for it.

First version: Beacon Test sessions on the 5 x 5-tile layout. Sessions that
need `--at` (a Trial saved under one name but recorded on another mark, such
as the 2 Dec ones) are imported by hand as in the runbook.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from gateway import session_flow as sf

REPO_ROOT = Path(__file__).resolve().parents[1]


# --- status (plain text, no extras) ----------------------------------------------


def format_status(state: sf.SessionState) -> str:
    cfg = state.config
    lines = [
        f"Test session  {cfg.name}   ({cfg.session_dir.as_posix()}, layout {cfg.layout.as_posix()})",
        f"Results       {cfg.out_dir.as_posix()}",
        f"Channel       {cfg.channel}",
        "",
        f"{'':4}{'Position':<10}{'x, y (m)':<12}{'saved':<21}{'Anchors':<8}note",
    ]
    for p in state.points:
        mark = "x" if p.saved else " "
        saved = p.saved_at.replace("T", " ")[:16] if p.saved else "-"
        lines.append(f"[{mark}] {p.name:<10}{f'{p.x:g}, {p.y:g}':<12}{saved:<21}"
                     f"{(str(p.anchors) if p.saved else '-'):<8}{p.note}")
    if state.saved:
        scored = ", ".join(state.scored_points) or "none"
        fresh = "up to date" if state.results_fresh else "not up to date"
        lines += ["", f"Scored positions: {scored} ({fresh})"]
    warning = sf.channel_warning(cfg)
    if warning:
        lines += ["", f"Note: {warning}"]
    step = sf.next_step(state)
    lines += ["", f"Next: {step.advice}"]
    cmds = sf.next_commands(state)
    if cmds:
        lines += ["", "By hand (PowerShell, from the repo root):"]
        lines += [f"  {c.shown}" for c in cmds]
    return "\n".join(lines)


def pick_session_name(args, cfg_kwargs) -> Optional[str]:
    if args.session:
        return args.session
    sessions = sf.list_test_sessions(cfg_kwargs.get("recapture_dir", Path("data/recapture")))
    last = sf.last_session(cfg_kwargs.get("out_root", Path("out")))
    if last:
        return last
    return sessions[0] if sessions else None


# --- interactive wizard ------------------------------------------------------------


class Wizard:
    def __init__(self, config: sf.SessionConfig):
        import questionary
        from rich.console import Console

        self.q = questionary
        self.console = Console()
        self.config = config
        self.layout = sf.load_layout(config.layout)

    # small helpers ---------------------------------------------------------------

    def state(self) -> sf.SessionState:
        return sf.read_state(self.config, self.layout)

    def say_command(self, cmd: sf.Command) -> None:
        self.console.print(f"[dim]$ {cmd.shown}[/dim]", highlight=False)

    def pause(self) -> None:
        self.q.press_any_key_to_continue("Press any key to go back to the menu...").ask()

    def header(self, state: sf.SessionState) -> None:
        from rich.panel import Panel
        from rich.table import Table

        cfg = self.config
        table = Table(box=None, pad_edge=False, show_header=True, header_style="bold")
        for col in ("", "Position", "x, y (m)", "Saved", "Anchors", "Note"):
            table.add_column(col)
        step = sf.next_step(state)
        for p in state.points:
            mark = "[green]\[x][/green]" if p.saved else (
                "[yellow] > [/yellow]" if p.name == step.point else "\[ ]")
            table.add_row(mark, p.name, f"{p.x:g}, {p.y:g}",
                          p.saved_at.replace("T", " ")[11:16] if p.saved else "-",
                          str(p.anchors) if p.saved else "-", p.note)
        if state.saved:
            res = ("[green]up to date[/green]" if state.results_fresh
                   else "[yellow]not up to date[/yellow]")
            scored = ", ".join(state.scored_points) or "none"
        else:
            res, scored = "-", "none"
        self.console.clear()
        self.console.print(Panel(
            table,
            title=f"[bold]Test session {cfg.name}[/bold]  ({cfg.device}, channel "
                  f"{cfg.channel}, {cfg.layout.name})",
            subtitle=f"saved in {cfg.session_dir.as_posix()}  |  results in {cfg.out_dir.as_posix()}",
        ))
        self.console.print(f"Scored: {scored} ({res})")
        warning = sf.channel_warning(cfg)
        if warning:
            self.console.print(f"[yellow]{warning}[/yellow]")
        self.console.print(f"[bold cyan]Next:[/bold cyan] {step.advice}\n")

    # the menu --------------------------------------------------------------------

    def run(self) -> int:
        first = True
        while True:
            state = self.state()
            self.header(state)
            step = sf.next_step(state)
            choices, default = self.menu_choices(state, step, first)
            first = False
            pick = self.q.select("What do you want to do?", choices=choices,
                                 default=default, use_shortcuts=False).ask()
            if pick is None or pick == "quit":
                return 0
            try:
                self.dispatch(pick)
            except KeyboardInterrupt:
                self.console.print("\n[yellow]Interrupted.[/yellow]")
                self.pause()

    def menu_choices(self, state, step, first):
        Choice = self.q.Choice
        choices = [Choice("Read the instructions", "instructions"),
                   Choice("Pre-flight checks (network, Relay, layout)", "preflight")]
        for p in state.points:
            label = (f"Record {p.name} again (saved {p.saved_at[11:16]})" if p.saved
                     else f"Record {p.name} at ({p.x:g}, {p.y:g}) m")
            choices.append(Choice(label, f"record:{p.name}"))
        n = len(state.saved)
        choices.append(Choice(f"Import + score ({n} saved position{'s' if n != 1 else ''})",
                              "score", disabled=None if n else "record a position first"))
        has_results = any(t is not None for t in state.results.values())
        choices.append(Choice("View results", "results",
                              disabled=None if has_results else "score first"))
        choices.append(Choice("Show the commands for the next step", "commands"))
        choices.append(Choice(f"Change the Wi-Fi channel (now {self.config.channel})", "channel"))
        choices.append(Choice("Switch / start another session", "session"))
        choices.append(Choice("Quit", "quit"))
        if first and not state.saved:
            default = "instructions"
        elif step.action == "record":
            default = f"record:{step.point}"
        else:
            default = step.action
        return choices, default

    def dispatch(self, pick: str) -> None:
        if pick == "instructions":
            self.instructions()
        elif pick == "preflight":
            self.preflight()
        elif pick.startswith("record:"):
            self.record(pick.split(":", 1)[1])
        elif pick == "score":
            self.score()
        elif pick == "results":
            self.results()
        elif pick == "commands":
            self.console.print(format_status(self.state()), highlight=False)
            self.pause()
        elif pick == "session":
            name = choose_session(self.q, self.config)
            if name:
                cfg = sf.SessionConfig(**{**self.config.__dict__, "name": name})
                self.config = sf.SessionConfig(**{**cfg.__dict__,
                                                  "channel": ask_channel(self.q, cfg)})
                sf.remember_session(name, self.config.out_root, self.config.channel)
        elif pick == "channel":
            self.config = sf.SessionConfig(**{**self.config.__dict__,
                                              "channel": ask_channel(self.q, self.config)})
            sf.remember_session(self.config.name, self.config.out_root, self.config.channel)

    # steps -----------------------------------------------------------------------

    def instructions(self) -> None:
        from rich.panel import Panel
        self.console.print(Panel(sf.instructions(self.config.channel), title="Instructions"))
        self.pause()

    def preflight(self) -> None:
        state = self.state()
        self.console.print("Running checks (the Relay check listens for about 6 s)...")
        results = sf.preflight(state, self.layout)
        for r in results:
            icon = {True: "[green]OK  [/green]", False: "[red]FAIL[/red]",
                    None: "[yellow]??  [/yellow]"}[r.ok]
            self.console.print(f"  {icon} {r.name}: {r.detail}", highlight=False)
        self.console.print("\nCheck by eye (the wizard can't detect these):")
        for item in (f"TP-Link, Relay, Anchors and Beacon all on channel {self.config.channel}",
                     "Anchors on their stands, powered, Serial Monitors closed",
                     "Beacon on and its MAC is the layout's `beacon:`"):
            self.console.print(f"  [ ] {item}")
        self.pause()

    def record(self, point: str) -> None:
        from rich.live import Live
        from rich.markup import escape
        from rich.panel import Panel
        from gateway.check_point import SPAN_S, assess, format_check

        state = self.state()
        p = next(x for x in state.points if x.name == point)
        replace = p.saved
        if replace and not self.q.confirm(
                f"{point} is already saved ({p.saved_at.replace('T', ' ')}). Record it "
                "again? The old recording moves to _superseded/.", default=False).ask():
            return
        self.console.print(Panel(
            f"Put the {self.config.device.capitalize()} on [bold]{point}[/bold] at "
            f"[bold]({p.x:g}, {p.y:g}) m[/bold], then stand back.\n"
            "Recording stops by itself at GOOD (about 4:30). Ctrl+C stops it early.",
            title=f"Record {point}"))
        if not self.q.confirm("Ready? Start recording", default=True).ask():
            return

        mac = self.layout.devices[self.config.device].mac
        anchors = sorted(self.layout.anchors)
        before = sf.capture_stamps(self.config.data_dir)
        log_path = Path(self.config.data_dir) / "_wizard" / \
            f"listener_{datetime.now():%Y%m%d_%H%M%S}.log"
        self.say_command(sf.listen_command(self.config))
        proc = sf.start_listener(self.config, log_path)
        tail = sf.FreshTail(self.config.data_dir, before)
        started = time.time()
        verdict = "NO BEACON"
        stopped_by = "good"
        try:
            with Live(console=self.console, refresh_per_second=2, transient=False) as live:
                while True:
                    if proc.poll() is not None:
                        stopped_by = "listener"
                        break
                    records = tail.poll()
                    status = escape(sf.listener_status(log_path))
                    if not records:
                        waited = time.time() - started
                        body = (f"Waiting for this recording's first Anchor data... "
                                f"{waited:.0f} s\nListener: {status or 'starting'}")
                        if waited > 20:
                            body += ("\n[yellow]Nothing yet: is the Relay sending "
                                     "(heartbeats above)? Anchors on? Beacon on?[/yellow]")
                    else:
                        check = assess(records, mac, anchors, now=time.time())
                        verdict = check.state
                        body = (escape(format_check(check, SPAN_S)) +
                                f"\n\nListener: {status}\nRecording {tail.stamp}. "
                                "Ctrl+C stops early.")
                        if verdict == "GOOD":
                            live.update(Panel(body, title=f"{point}: GOOD", border_style="green"))
                            break
                    color = {"GOOD": "green", "WEAK": "red", "NO BEACON": "red"}.get(verdict, "cyan")
                    live.update(Panel(body, title=f"Recording {point}: {verdict}",
                                      border_style=color))
                    time.sleep(2.0)
        except KeyboardInterrupt:
            stopped_by = "user"
        finally:
            sf.stop_listener(proc)

        if stopped_by == "listener":
            self.console.print(f"[red]The listener stopped by itself:[/red] "
                               f"{escape(sf.listener_status(log_path))}\nFull log: {log_path}",
                               highlight=False)
            self.pause()
            return
        if tail.stamp is None:
            self.console.print("[red]No data was recorded for this position.[/red] "
                               "Run the pre-flight checks.")
            self.pause()
            return
        self.save(point, verdict, replace)

    def save(self, point: str, verdict: str, replace: bool) -> None:
        from gateway.save_point import layout_points, save_point

        Choice = self.q.Choice
        if verdict == "GOOD":
            choices = [Choice(f"Save as {point}", "save"),
                       Choice("Discard it (record again later)", "discard")]
        else:
            self.console.print(f"[yellow]Stopped at {verdict}.[/yellow] A position saved "
                               "now is marked in its note and may be SHORT.")
            choices = [Choice(f"Save {point} anyway (with a note)", "force"),
                       Choice("Discard it (record again later)", "discard")]
        pick = self.q.select("This recording:", choices=choices).ask()
        if pick in (None, "discard"):
            self.console.print("Not saved. The raw files stay in data/.")
            self.pause()
            return
        default_note = f"{self.config.device}, ch{self.config.channel}" + ("" if verdict == "GOOD" else f", {verdict}")
        note = self.q.text("Field note for points_log.csv:", default=default_note).ask() or ""
        force = pick == "force" or self.config.device != "beacon"
        self.say_command(sf.save_command(self.config, point, note, replace, force))
        try:
            s = save_point(point, self.config.data_dir, self.config.session_dir,
                           layout_points(self.config.layout), replace=replace, note=note,
                           beacon_mac=self.layout.devices[self.config.device].mac.lower(),
                           force=force)
        except (ValueError, OSError) as exc:
            self.console.print(f"[red]NOT SAVED:[/red] {exc}")
            self.pause()
            return
        rows = ", ".join(f"{a} {n}" for a, n in s["rows"].items())
        self.console.print(f"[green]{point} saved[/green] -> {s['dest']}  ({rows} rows)")
        if s["missing_anchors"]:
            self.console.print(f"[yellow]Only {len(s['rows'])} Anchors recorded: "
                               "consider recording it again.[/yellow]")
        self.pause()

    def score(self) -> None:
        state = self.state()
        saved = state.saved
        msg = f"Score {', '.join(saved)}?"
        if state.unsaved:
            msg += f" ({', '.join(state.unsaved)} not recorded: scored without them)"
        if not self.q.confirm(msg, default=True).ask():
            return
        for cmd in sf.score_plan(state)[:-len(sf.GATES)]:
            self.say_command(cmd)
        try:
            sf.prepare_score_dir(self.config, saved,
                                 log=lambda m: self.console.print(f"  {m}", highlight=False))
        except (FileNotFoundError, ValueError) as exc:
            self.console.print(f"[red]Import failed:[/red] {exc}")
            self.pause()
            return
        for gate, value in sf.GATES:
            cmd = sf.score_command(self.config, gate, value)
            self.console.rule(f"Scoring, stability gate {value:g}")
            self.say_command(cmd)
            code = subprocess.call(cmd.argv)
            if code != 0:
                self.console.print(f"[red]Scoring failed (exit {code}).[/red] "
                                   "Is the scout extra installed (uv run --extra scout ...)?")
                self.pause()
                return
        self.results()

    def results(self) -> None:
        from rich import box
        from rich.table import Table

        for gate, value in sf.GATES:
            path = self.config.out_dir / gate / "proposed.json"
            if not path.exists():
                continue
            rows = sf.read_results(path, self.layout)
            table = Table(title=f"Stability gate {value:g}", title_justify="left",
                          caption=path.as_posix(), caption_justify="left",
                          box=box.SIMPLE_HEAD)
            for col in ("Method", "Pos", "Est.", "Mean", "Med.", "p90", "Zone", "Middle"):
                table.add_column(col, justify="left" if col in ("Method", "Pos") else "right",
                                 no_wrap=True)
            for r in rows:
                def m(v):
                    return "-" if v is None else f"{v:.2f}"
                table.add_row(r.method, r.trial, f"{r.estimates}/{r.windows}", m(r.mae), m(r.median), m(r.p90),
                              "-" if r.zone_acc is None else f"{100 * r.zone_acc:.0f}%",
                              f"{r.centre_guess:.2f}")
            self.console.print(table)
        self.console.print("Est.: windows with an estimate / all windows. Mean, Med., p90: "
                           "distance from the true spot, in metres. Middle: the error of always "
                           "guessing the middle of the area; a method is only useful "
                           "where it beats it.")
        self.pause()


def ask_channel(q, config: sf.SessionConfig) -> int:
    """The session's Wi-Fi channel; defaults to what its notes say."""
    default = sf.default_channel(config)
    answer = q.text("Wi-Fi channel the TP-Link, Anchors and Beacon are on (1-13):",
                    default=str(default),
                    validate=lambda t: (t.strip().isdigit() and 1 <= int(t) <= 13)
                    or "a channel from 1 to 13").ask()
    return int(answer) if answer else default


def choose_session(q, base: sf.SessionConfig) -> Optional[str]:
    existing = sf.list_test_sessions(base.recapture_dir)
    Choice = q.Choice
    suggested = f"test_{base.device}_{datetime.now():%Y%m%d}"
    choices = [Choice(f"New session ({suggested} or your own name)", "__new__")]
    choices += [Choice(name, name) for name in existing]
    pick = q.select("Which Test session?", choices=choices,
                    default=base.name if base.name in existing else None).ask()
    if pick is None:
        return None
    if pick == "__new__":
        name = q.text("Session folder name (under data/recapture/):", default=suggested,
                      validate=lambda t: bool(t.strip()) and all(
                          c.isalnum() or c in "_-" for c in t.strip())
                      or "letters, digits, _ and - only").ask()
        return name.strip() if name else None
    return pick


# --- entry point -------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="gateway.wizard", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", choices=["run", "status"], default="run")
    ap.add_argument("--session", help="Test session folder under data/recapture/")
    ap.add_argument("--layout", type=Path, default=sf.TILES_LAYOUT)
    ap.add_argument("--channel", type=int,
                    help="Wi-Fi channel of the session (default: from its notes, else the last used, else 11)")
    ap.add_argument("--recapture-dir", type=Path, default=Path("data/recapture"))
    ap.add_argument("--out-root", type=Path, default=Path("out"))
    ap.add_argument("--no-chdir", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    if not args.no_chdir:
        os.chdir(REPO_ROOT)   # every path here is relative to the repo root
    cfg_kwargs = {"layout": args.layout, "recapture_dir": args.recapture_dir,
                  "out_root": args.out_root}

    if args.command == "status":
        name = pick_session_name(args, cfg_kwargs)
        if not name:
            print("No Test session yet. Start one with: make wizard "
                  "(or uv run --extra scout --extra wizard python -m gateway.wizard)")
            return 0
        cfg = sf.SessionConfig(name=name, **cfg_kwargs)
        cfg.channel = args.channel or sf.default_channel(cfg)
        print(format_status(sf.read_state(cfg)))
        return 0

    try:
        import questionary  # noqa: F401
        import rich  # noqa: F401
    except ImportError:
        print("The wizard needs its extra packages. Run it as:\n"
              "  uv run --extra scout --extra wizard python -m gateway.wizard\n"
              "(`uv run python -m gateway.wizard status` works without them.)",
              file=sys.stderr)
        return 2
    import questionary

    base = sf.SessionConfig(name=args.session or "", **cfg_kwargs)
    name = args.session or choose_session(questionary, sf.SessionConfig(
        name=sf.last_session(args.out_root) or "", **cfg_kwargs))
    if not name:
        return 0
    config = sf.SessionConfig(**{**base.__dict__, "name": name})
    config.channel = args.channel or ask_channel(questionary, config)
    sf.remember_session(name, args.out_root, config.channel)
    try:
        return Wizard(config).run()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
