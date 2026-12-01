"""Command line: `python -m showfinder run`, `python -m showfinder import-artists`."""
from __future__ import annotations

import argparse
import html
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import calendar, config, newsletter, notify, pipeline
from .models import Event, norm
from .state import State

log = logging.getLogger("showfinder")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def newsletter_due(now: datetime, cfg: dict, last_sent: str) -> bool:
    day = DAYS.index(str(cfg.get("day", "tuesday")).lower())
    hour = int(cfg.get("hour", 18))
    return now.weekday() == day and now.hour >= hour and last_sent != now.date().isoformat()


def write_site(root: Path, events: list[Event], html_body: str, settings: config.Settings, now: datetime) -> None:
    docs = root / "docs"
    calendar.write_feeds(events, docs, settings.tz)
    site = settings["newsletter"].get("site_url", "").rstrip("/")
    feeds = "".join(
        f'<li><a href="{f}">{html.escape(name)}</a> — <code>{site}/{f}</code></li>'
        for f, (name, _) in calendar.FEEDS.items())
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(settings['newsletter'].get('title', 'Shows'))}</title></head>
<body style="margin:16px">
{html_body}
<div style="max-width:720px;margin:24px auto;font-family:Arial,sans-serif;font-size:13px;color:#555">
<h3>Calendar feeds</h3><p>Subscribe by URL in Google Calendar (Other calendars → From URL) or Apple Calendar
(File → New Calendar Subscription).</p><ul>{feeds}</ul>
<p>Updated {now:%Y-%m-%d %H:%M %Z}. <a href="newsletters/">Past newsletters</a></p></div>
</body></html>"""
    (docs / "index.html").write_text(page, encoding="utf-8")
    (docs / ".nojekyll").write_text("", encoding="utf-8")


def archive(root: Path, html_body: str, today: str) -> None:
    d = root / "docs" / "newsletters"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{today}.html").write_text(
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{today}</title></head><body>{html_body}</body></html>',
        encoding="utf-8")
    items = sorted((p.stem for p in d.glob("????-??-??.html")), reverse=True)
    links = "".join(f'<li><a href="{s}.html">{s}</a></li>' for s in items)
    (d / "index.html").write_text(f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Archive</title></head>'
                                  f'<body style="font-family:Arial,sans-serif"><h1>Past newsletters</h1><ul>{links}</ul>'
                                  f'</body></html>', encoding="utf-8")


def cmd_run(args) -> int:
    settings = config.load(Path(args.root) if args.root else None)
    root = settings.root
    now = datetime.now(ZoneInfo(settings.tz))
    today = now.date()
    if not settings.artists:
        log.warning("artists.yaml is empty — only salsa/genre discovery will work")

    events = pipeline.run(settings, today)
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "events.json").write_text(
        json.dumps([e.to_json() for e in events], indent=1, ensure_ascii=False), encoding="utf-8")

    state = State(root / "data" / "state.json")
    nl_cfg = {**settings["newsletter"], "max_picks": settings["scoring"].get("max_picks", 25)}
    sections = newsletter.build_sections(events, today, nl_cfg, state.last_sent)
    stats = settings.raw.get("_source_report", {})
    html_body = newsletter.render_html(sections, today, nl_cfg, stats, state.last_sent)
    write_site(root, events, html_body, settings, now)

    counts = {c: sum(e.category == c for e in events) for c in ("following", "discover", "salsa")}
    log.info("Kept %d shows: %s", len(events), counts)

    mode = args.newsletter
    due = mode == "always" or (mode == "auto" and newsletter_due(now, nl_cfg, state.last_sent))
    if due:
        subj = newsletter.subject(sections, today, nl_cfg)
        text = newsletter.render_text(sections, today, nl_cfg)
        if args.dry_run:
            (root / "docs" / "preview.html").write_text(html_body, encoding="utf-8")
            log.info("Dry run: newsletter written to docs/preview.html (subject: %s)", subj)
        else:
            sent = notify.send_email(subj, html_body, text)
            notify.send_push(subj, f"{counts['following']} following · {counts['discover']} picks",
                             nl_cfg.get("site_url", ""))
            archive(root, html_body, today.isoformat())
            if sent:
                state.last_sent = today.isoformat()
                state.save()
    else:
        log.info("Newsletter not due (mode=%s, now=%s, last_sent=%s)", mode, now.isoformat(), state.last_sent)
    return 0


def cmd_import(args) -> int:
    """Merge artist names (one per line, or a CSV with an 'Artist Name' column) into artists.yaml."""
    root = Path(args.root) if args.root else config.ROOT
    path = root / "artists.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = data or {}
    artists = data.get("artists") or []
    existing = {norm(a["name"] if isinstance(a, dict) else a) for a in artists}

    text = Path(args.file).read_text(encoding="utf-8-sig") if args.file != "-" else sys.stdin.read()
    names: list[str] = []
    lines = text.splitlines()
    if lines and "," in lines[0] and "artist" in lines[0].lower():
        import csv
        reader = csv.DictReader(lines)
        col = next(c for c in reader.fieldnames or [] if "artist" in c.lower())
        for row in reader:
            names.extend(n.strip() for n in (row.get(col) or "").split(",") if n.strip())
    else:
        names = [l.strip().lstrip("-").strip() for l in lines if l.strip() and not l.startswith("#")]

    added = 0
    for n in names:
        if norm(n) in existing:
            continue
        entry = {"name": n}
        if args.tag:
            entry["tags"] = list(args.tag)
        artists.append(entry)
        existing.add(norm(n))
        added += 1
    data["artists"] = sorted(artists, key=lambda a: norm(a["name"] if isinstance(a, dict) else a))
    header = path.read_text(encoding="utf-8").split("\nartists:")[0] + "\n" if path.exists() else ""
    path.write_text(header + yaml.safe_dump({"artists": data["artists"]}, sort_keys=False, allow_unicode=True),
                    encoding="utf-8")
    print(f"Added {added} artists ({len(artists)} total)")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="showfinder")
    p.add_argument("--root", help="repo root (default: this checkout)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="scrape, score, write calendars, maybe send the newsletter")
    r.add_argument("--newsletter", choices=["auto", "always", "never"], default="auto")
    r.add_argument("--dry-run", action="store_true", help="write docs/preview.html instead of emailing")
    r.set_defaults(func=cmd_run)
    i = sub.add_parser("import-artists", help="merge a list of artist names into artists.yaml")
    i.add_argument("file", help="text file (one name per line), CSV export, or - for stdin")
    i.add_argument("--tag", action="append", help="tag to add to new artists, e.g. --tag anywhere")
    i.set_defaults(func=cmd_import)
    args = p.parse_args(argv)
    return args.func(args)
