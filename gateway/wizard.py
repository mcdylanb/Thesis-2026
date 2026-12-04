"""Guided sessions: checks, record, save, score or report, in one menu.

    uv run --extra scout --extra wizard python -m gateway.wizard     # make wizard
    uv run python -m gateway.wizard status                           # make status

The menu moves with the arrow keys and runs a step with Enter. It always
offers the next step first (worked out from the folders on disk by
`gateway.session_flow`), and shows the equivalent command for every step it
runs, so nothing it does is hidden from a manual run.

Two kinds of session (the folder name says which):

- **Test session** (`data/recapture/test_*`): record P1-P4, then import and
  score them against the chosen Calibration (both stability gates).
- **Calibration session** (`data/recapture/calibration_*`): record the
  Reference points, run the radio map report (holes, Anchor coverage),
  re-record the holes, then "Use this Calibration" so Test sessions score
  against it. The accepted 2 Dec Calibration (`data/recapture/calibration`)
  opens read-only.

`status` needs no extra packages: it prints where the session stands, what
to do next and the exact PowerShell lines for it.

The Beacon is the recorded device. Sessions that need `--at` (a Trial saved
under one name but recorded on another mark, such as the 2 Dec ones) are
imported by hand as in the runbook.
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
    title = "Test session " if cfg.kind == "test" else "Calibration  "
    lines = [
        f"{title} {cfg.name}   ({cfg.session_dir.as_posix()}, layout {cfg.layout.as_posix()})"
        + ("   READ-ONLY" if cfg.read_only else ""),
        f"Output        {cfg.out_dir.as_posix()}",
        f"Channel       {cfg.channel}",
    ]
    if cfg.kind == "test":
        lines.append(f"Radio map     {cfg.calibration_name} "
                     f"(channel {sf.calibration_channel(cfg)})")
    elif cfg.calibration_name == cfg.name:
        lines.append("Radio map     this Calibration is the one Test sessions use")
    lines += ["", f"{'':4}{'Point':<10}{'x, y (m)':<12}{'saved':<21}{'Anchors':<8}note"]
    for p in state.points:
        mark = "x" if p.saved else " "
        saved = p.saved_at.replace("T", " ")[:16] if p.saved else "-"
        lines.append(f"[{mark}] {p.name:<10}{f'{p.x:g}, {p.y:g}':<12}{saved:<21}"
                     f"{(str(p.anchors) if p.saved else '-'):<8}{p.note}")
    if state.saved:
        done = ", ".join(state.processed_points) or "none"
        fresh = "up to date" if state.outputs_fresh else "not up to date"
        what = "Scored" if cfg.kind == "test" else "In the report"
        lines += ["", f"{what}: {done} ({fresh})"]
    if state.holes:
        lines.append("Report holes: " + ", ".join(
            f"{p} ({n} sufficient windows)" for p, n, _ in state.holes))
    warning = sf.channel_warning(cfg)
    if warning:
        lines += ["", f"Note: {warning}"]
    step = sf.next_step(state)
    lines += ["", f"Next: {step.advice}"]
    if step.action == "record":
        layout = sf.load_layout(cfg.layout)
        lines.append(f"      {sf.placement(layout, step.point)}")
    cmds = sf.next_commands(state)
    if cmds:
        lines += ["", "By hand (PowerShell, from the repo root):"]
        lines += [f"  {c.shown}" for c in cmds]
    return "\n".join(lines)


def pick_session_name(args, cfg_kwargs) -> Optional[str]:
    if args.session:
        return args.session
    last = sf.last_session(cfg_kwargs.get("out_root", Path("out")))
    if last:
        return last
    sessions = sf.list_sessions(cfg_kwargs.get("recapture_dir", Path("data/recapture")))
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
        from rich.markup import escape
        self.console.print(f"[dim]$ {escape(cmd.shown)}[/dim]", highlight=False)

    def pause(self) -> None:
        self.q.press_any_key_to_continue("Press any key to go back to the menu...").ask()

    def set_config(self, **changes) -> None:
        self.config = sf.replace(self.config, **changes)

    def header(self, state: sf.SessionState) -> None:
        from rich.markup import escape
        from rich.panel import Panel
        from rich.table import Table

        cfg = self.config
        table = Table(box=None, pad_edge=False, show_header=True, header_style="bold")
        for col in ("", "Point", "x, y (m)", "Saved", "Anchors", "Note"):
            table.add_column(col)
        step = sf.next_step(state)
        holes = {p for p, _, _ in state.holes}
        for p in state.points:
            if p.name == step.point:
                mark = "[yellow] > [/yellow]"
            elif p.name in holes:
                mark = "[red]\\[!][/red]"
            elif p.saved:
                mark = "[green]\\[x][/green]"
            else:
                mark = "\\[ ]"
            table.add_row(mark, p.name, f"{p.x:g}, {p.y:g}",
                          p.saved_at.replace("T", " ")[11:16] if p.saved else "-",
                          str(p.anchors) if p.saved else "-", escape(p.note))
        if state.saved:
            res = ("[green]up to date[/green]" if state.outputs_fresh
                   else "[yellow]not up to date[/yellow]")
            done = ", ".join(state.processed_points) or "none"
        else:
            res, done = "-", "none"
        kind = "Test session" if cfg.kind == "test" else "Calibration session"
        ro = "  [red]READ-ONLY[/red]" if cfg.read_only else ""
        self.console.clear()
        self.console.print(Panel(
            table,
            title=f"[bold]{kind} {cfg.name}[/bold]{ro}  ({cfg.device}, channel "
                  f"{cfg.channel}, {cfg.layout.name})",
            subtitle=f"saved in {cfg.session_dir.as_posix()}  |  output in {cfg.out_dir.as_posix()}",
        ))
        if cfg.kind == "test":
            self.console.print(f"Radio map: {cfg.calibration_name} "
                               f"(channel {sf.calibration_channel(cfg)})   Scored: {done} ({res})")
        else:
            using = ("  [green]in use as the Radio map[/green]"
                     if cfg.calibration_name == cfg.name else "")
            self.console.print(f"In the report: {done} ({res}){using}")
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
        cfg = self.config
        choices = [Choice("Read the instructions (and the floor map)", "instructions"),
                   Choice("Pre-flight checks (network, Relay, layout)", "preflight")]
        for p in state.points:
            label = (f"Record {p.name} again (saved {p.saved_at[11:16]})" if p.saved
                     else f"Record {p.name} at ({p.x:g}, {p.y:g}) m")
            choices.append(Choice(label, f"record:{p.name}",
                                  disabled="read-only session" if cfg.read_only else None))
        n = len(state.saved)
        has_output = any(t is not None for t in state.outputs.values())
        plural = "s" if n != 1 else ""
        if cfg.kind == "test":
            choices.append(Choice(f"Import + score ({n} saved position{plural})", "score",
                                  disabled=None if n else "record a position first"))
            choices.append(Choice("View results", "results",
                                  disabled=None if has_output else "score first"))
        else:
            choices.append(Choice(f"Run the radio map report ({n} saved point{plural})",
                                  "report", disabled=None if n else "record a point first"))
            choices.append(Choice("View the report", "results",
                                  disabled=None if has_output else "run the report first"))
            in_use = cfg.calibration_name == cfg.name
            choices.append(Choice("Use this Calibration for Test sessions", "use",
                                  disabled="already in use" if in_use else (
                                      None if state.outputs_fresh else "run the report first")))
        choices.append(Choice("Show the commands for the next step", "commands"))
        choices.append(Choice(f"Change the Wi-Fi channel (now {cfg.channel})", "channel"))
        choices.append(Choice("Switch / start another session", "session"))
        choices.append(Choice("Quit", "quit"))
        if first and not state.saved and not cfg.read_only:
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
        elif pick == "report":
            self.report()
        elif pick == "results":
            self.results() if self.config.kind == "test" else self.view_report()
        elif pick == "use":
            self.use_calibration()
        elif pick == "commands":
            self.console.print(format_status(self.state()), highlight=False)
            self.pause()
        elif pick == "session":
            picked = choose_session(self.q, self.config)
            if picked:
                name, kind = picked
                self.set_config(name=name, kind=kind)
                self.set_config(channel=ask_channel(self.q, self.config))
                sf.remember_session(name, self.config.out_root, self.config.channel)
        elif pick == "channel":
            self.set_config(channel=ask_channel(self.q, self.config))
            sf.remember_session(self.config.name, self.config.out_root, self.config.channel)

    # steps -----------------------------------------------------------------------

    def instructions(self) -> None:
        from rich.markup import escape
        from rich.panel import Panel
        self.console.print(Panel(escape(sf.instructions(self.config, self.layout)),
                                 title="Instructions"))
        self.pause()

    def preflight(self) -> None:
        from rich.markup import escape
        state = self.state()
        self.console.print("Running checks (the Relay check listens for about 6 s)...")
        for r in sf.preflight(state, self.layout):
            icon = {True: "[green]OK  [/green]", False: "[red]FAIL[/red]",
                    None: "[yellow]??  [/yellow]"}[r.ok]
            self.console.print(f"  {icon} {r.name}: {escape(r.detail)}", highlight=False)
        self.console.print("\nCheck by eye (the wizard can't detect these):")
        for item in (f"TP-Link, Relay, Anchors and Beacon all on channel {self.config.channel}",
                     "Anchors on their stands, powered, Serial Monitors closed",
                     "Beacon on and its MAC is the layout's `beacon:`"):
            self.console.print(f"  \\[ ] {item}")
        self.pause()

    def record(self, point: str) -> None:
        from rich.live import Live
        from rich.markup import escape
        from rich.panel import Panel
        from gateway.check_point import SPAN_S, format_check

        state = self.state()
        p = next(x for x in state.points if x.name == point)
        replace = p.saved
        if replace and not self.q.confirm(
                f"{point} is already saved ({p.saved_at.replace('T', ' ')}). Record it "
                "again? The old recording moves to _superseded/.", default=False).ask():
            return
        where = sf.placement(self.layout, point)
        self.console.print(Panel(
            f"Put the {self.config.device.capitalize()} on [bold]{point}[/bold] at "
            f"[bold]({p.x:g}, {p.y:g}) m[/bold], then stand back.\n{escape(where)}\n\n"
            f"{escape(sf.mini_map(self.layout, point))}\n\n"
            "Recording stops by itself at GOOD (about 4:30). Ctrl+C stops it early.",
            title=f"Record {point}"))
        if not self.q.confirm("Ready? Start recording", default=True).ask():
            return

        rec = sf.Recorder(self.config, self.layout, self.layout.devices[self.config.device].mac)
        self.say_command(rec.command)
        rec.start()
        verdict, stopped_by = "WAITING", "good"
        try:
            with Live(console=self.console, refresh_per_second=2, transient=False) as live:
                while True:
                    u = rec.poll()
                    if u.listener_died:
                        stopped_by = "listener"
                        break
                    status = escape(u.listener_status)
                    if not u.has_data:
                        body = (f"Waiting for this recording's first Anchor data... "
                                f"{u.waited_s:.0f} s\nListener: {status or 'starting'}")
                        if u.waited_s > 20:
                            body += ("\n[yellow]Nothing yet: is the Relay sending "
                                     "(heartbeats above)? Anchors on? Beacon on?[/yellow]")
                    else:
                        verdict = u.verdict
                        body = (escape(format_check(u.check, SPAN_S)) +
                                f"\n\nListener: {status}\nRecording {rec.stamp}. "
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
            rec.stop()

        if stopped_by == "listener":
            self.console.print(f"[red]The listener stopped by itself:[/red] "
                               f"{escape(sf.listener_status(rec.log_path))}\n"
                               f"Full log: {rec.log_path}", highlight=False)
            self.pause()
            return
        if rec.stamp is None:
            self.console.print("[red]No data was recorded for this point.[/red] "
                               "Run the pre-flight checks.")
            self.pause()
            return
        self.save(point, verdict, replace)

    def save(self, point: str, verdict: str, replace: bool) -> None:
        from rich.markup import escape
        from gateway.save_point import layout_points, save_point

        Choice = self.q.Choice
        if verdict == "GOOD":
            choices = [Choice(f"Save as {point}", "save"),
                       Choice("Discard it (record again later)", "discard")]
        else:
            self.console.print(f"[yellow]Stopped at {verdict}.[/yellow] A point saved "
                               "now is marked in its note and may be SHORT.")
            choices = [Choice(f"Save {point} anyway (with a note)", "force"),
                       Choice("Discard it (record again later)", "discard")]
        pick = self.q.select("This recording:", choices=choices).ask()
        if pick in (None, "discard"):
            self.console.print("Not saved. The raw files stay in data/.")
            self.pause()
            return
        default_note = f"{self.config.device}, ch{self.config.channel}" + (
            "" if verdict == "GOOD" else f", {verdict}")
        note = self.q.text("Field note for points_log.csv:", default=default_note).ask() or ""
        force = pick == "force" or self.config.device != "beacon"
        self.say_command(sf.save_command(self.config, point, note, replace, force))
        try:
            s = save_point(point, self.config.data_dir, self.config.session_dir,
                           layout_points(self.config.layout), replace=replace, note=note,
                           beacon_mac=self.layout.devices[self.config.device].mac.lower(),
                           force=force)
        except (ValueError, OSError) as exc:
            self.console.print(f"[red]NOT SAVED:[/red] {escape(str(exc))}")
            self.pause()
            return
        rows = ", ".join(f"{a} {n}" for a, n in s["rows"].items())
        self.console.print(f"[green]{point} saved[/green] -> {s['dest']}  ({rows} rows)")
        if s["missing_anchors"]:
            self.console.print(f"[yellow]Only {len(s['rows'])} Anchors recorded: "
                               "consider recording it again.[/yellow]")
        self.pause()

    def score(self) -> None:
        from rich.markup import escape
        state = self.state()
        saved = state.saved
        msg = f"Score {', '.join(saved)} against the Calibration {self.config.calibration_name}?"
        if state.unsaved:
            msg += f" ({', '.join(state.unsaved)} not recorded: scored without them)"
        if not self.q.confirm(msg, default=True).ask():
            return
        for cmd in sf.score_plan(state)[:-len(sf.GATES)]:
            self.say_command(cmd)
        try:
            sf.prepare_score_dir(self.config, saved,
                                 log=lambda m: self.console.print(f"  {escape(m)}", highlight=False))
        except (FileNotFoundError, ValueError) as exc:
            self.console.print(f"[red]Import failed:[/red] {escape(str(exc))}")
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
                table.add_row(r.method, r.trial, f"{r.estimates}/{r.windows}", m(r.mae),
                              m(r.median), m(r.p90),
                              "-" if r.zone_acc is None else f"{100 * r.zone_acc:.0f}%",
                              f"{r.centre_guess:.2f}")
            self.console.print(table)
        self.console.print("Est.: windows with an estimate / all windows. Mean, Med., p90: "
                           "distance from the true spot, in metres. Middle: the error of always "
                           "guessing the middle of the area; a method is only useful "
                           "where it beats it.")
        self.pause()

    def report(self) -> None:
        from rich.markup import escape
        state = self.state()
        msg = f"Run the radio map report on {', '.join(state.saved)}?"
        if state.unsaved:
            msg += f" ({', '.join(state.unsaved)} not recorded yet)"
        if not self.q.confirm(msg, default=True).ask():
            return
        plan = sf.report_plan(state)
        self.say_command(plan[0])
        try:
            sf.prepare_report_dir(self.config,
                                  log=lambda m: self.console.print(f"  {escape(m)}", highlight=False))
        except (FileNotFoundError, ValueError) as exc:
            self.console.print(f"[red]Import failed:[/red] {escape(str(exc))}")
            self.pause()
            return
        self.console.rule("Radio map report")
        self.say_command(plan[1])
        code = subprocess.call(plan[1].argv, stdout=subprocess.DEVNULL)
        if code != 0:
            self.console.print(f"[red]The report failed (exit {code}).[/red]")
            self.pause()
            return
        self.view_report()

    def view_report(self) -> None:
        from rich import box
        from rich.table import Table

        state = self.state()
        if not state.report:
            self.console.print("No report yet: run it first.")
            self.pause()
            return
        table = Table(title=f"Radio map report: {self.config.name}", title_justify="left",
                      caption=(self.config.out_dir / "report" / "report.md").as_posix(),
                      caption_justify="left", box=box.SIMPLE_HEAD)
        for col in ("Point", "x, y", "Windows", "Sufficient", "Status", "Anchors heard"):
            table.add_column(col, justify="right" if col in ("Windows", "Sufficient") else "left",
                             no_wrap=True)
        for r in sf.read_report(state.report):
            status = ("[green]OK[/green]" if r.hole is None else
                      "[red]empty[/red]" if r.hole == "empty" else "[yellow]below 30[/yellow]")
            table.add_row(r.point, f"{r.x:g}, {r.y:g}", str(r.windows), str(r.sufficient),
                          status, " ".join(r.heard) or "-")
        self.console.print(table)
        af = state.report.get("above_floor", {})
        if af.get("rate") is not None:
            self.console.print(f"Above -80 dBm: {100 * af['rate']:.0f} % of Anchor "
                               f"observations; Sniper-eligible windows: "
                               f"{100 * (af.get('sniper_eligible_rate') or 0):.0f} %.")
        recapture = state.report.get("recapture", [])
        if recapture and self.config.read_only:
            self.console.print(f"[yellow]Fewer than 30 sufficient windows:[/yellow] "
                               f"{', '.join(recapture)}. This folder is read-only: record "
                               "them in a new Calibration session.")
        elif recapture:
            self.console.print(f"[yellow]Record again (fewer than 30 sufficient windows):"
                               f"[/yellow] {', '.join(recapture)}")
        else:
            self.console.print("[green]Every point has 30+ sufficient windows.[/green]")
        if not state.outputs_fresh:
            self.console.print("[yellow]The report is older than the newest recording: "
                               "run it again.[/yellow]")
        self.pause()

    def use_calibration(self) -> None:
        cfg = self.config
        holes = self.state().holes
        msg = f"Use {cfg.name} (channel {cfg.channel}) as the Radio map for Test sessions?"
        if holes:
            msg += f" It still has {len(holes)} point(s) under 30 sufficient windows."
        if not self.q.confirm(msg, default=not holes).ask():
            return
        sf.choose_calibration(cfg.name, cfg.out_root)
        self.set_config(calibration_name=cfg.name)
        self.console.print(f"[green]Test sessions now score against {cfg.name}.[/green] "
                           f"Record them on channel {cfg.channel}.")
        self.pause()


def ask_channel(q, config: sf.SessionConfig) -> int:
    """The session's Wi-Fi channel; defaults to what its notes say."""
    default = sf.default_channel(config)
    answer = q.text("Wi-Fi channel the TP-Link, Anchors and Beacon are on (1-13):",
                    default=str(default),
                    validate=lambda t: (t.strip().isdigit() and 1 <= int(t) <= 13)
                    or "a channel from 1 to 13").ask()
    return int(answer) if answer else default


def choose_session(q, base: sf.SessionConfig):
    """(name, kind) of an existing or new session, or None."""
    existing = sf.list_sessions(base.recapture_dir)
    Choice = q.Choice
    choices = [Choice("New Test session", "__new_test__"),
               Choice("New Calibration session", "__new_calibration__")]
    for name in existing:
        kind = sf.infer_kind(name)
        tag = ("Calibration, read-only" if name == sf.ACCEPTED_CALIBRATION
               else "Calibration" if kind == "calibration" else "Test")
        choices.append(Choice(f"{name}  ({tag})", name))
    pick = q.select("Which session?", choices=choices,
                    default=base.name if base.name in existing else None).ask()
    if pick is None:
        return None
    if pick.startswith("__new_"):
        kind = pick[len("__new_"):-2]
        suggested = (f"test_{base.device}_{datetime.now():%Y%m%d}" if kind == "test"
                     else f"calibration_{datetime.now():%Y%m%d}")
        name = q.text("Session folder name (under data/recapture/):", default=suggested,
                      validate=lambda t: sf.check_new_session_name(t, base.recapture_dir)
                      or True).ask()
        return (name.strip(), kind) if name else None
    return pick, sf.infer_kind(pick)


# --- entry point -------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="gateway.wizard", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", choices=["run", "status"], default="run")
    ap.add_argument("--session", help="session folder under data/recapture/")
    ap.add_argument("--kind", choices=sf.KINDS,
                    help="test or calibration (default: from the folder name)")
    ap.add_argument("--layout", type=Path, default=sf.TILES_LAYOUT)
    ap.add_argument("--channel", type=int,
                    help="Wi-Fi channel of the session (default: from its notes, else the last used, else 11)")
    ap.add_argument("--calibration",
                    help="Calibration Test sessions score against (default: the one chosen in the wizard)")
    ap.add_argument("--recapture-dir", type=Path, default=Path("data/recapture"))
    ap.add_argument("--out-root", type=Path, default=Path("out"))
    ap.add_argument("--no-chdir", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    if not args.no_chdir:
        os.chdir(REPO_ROOT)   # every path here is relative to the repo root
    cfg_kwargs = {"layout": args.layout, "recapture_dir": args.recapture_dir,
                  "out_root": args.out_root,
                  "calibration_name": args.calibration or sf.chosen_calibration(args.out_root)}

    if args.command == "status":
        name = pick_session_name(args, cfg_kwargs)
        if not name:
            print("No session yet. Start one with: make wizard "
                  "(or uv run --extra scout --extra wizard python -m gateway.wizard)")
            return 0
        cfg = sf.SessionConfig(name=name, kind=args.kind or "", **cfg_kwargs)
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

    if args.session:
        name, kind = args.session, args.kind or sf.infer_kind(args.session)
    else:
        last = sf.last_session(args.out_root) or ""
        picked = choose_session(questionary, sf.SessionConfig(name=last, **cfg_kwargs))
        if not picked:
            return 0
        name, kind = picked
    config = sf.SessionConfig(name=name, kind=kind, **cfg_kwargs)
    config.channel = args.channel or ask_channel(questionary, config)
    sf.remember_session(name, args.out_root, config.channel)
    try:
        return Wizard(config).run()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
