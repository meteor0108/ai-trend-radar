#!/usr/bin/env python3
"""Maintain the site's data files for the daily digest job.

  python3 scripts/publish_day.py seen [--today YYYY-MM-DD] [--days 14]
      Print already-published item ids (all days) and recent keyword terms, as JSON.
      Pass --today to leave out today's file when a run is being redone.

  python3 scripts/publish_day.py publish data/days/YYYY-MM-DD.json
      Validate and normalize the day file, drop items published on other days,
      renumber overall and per-platform ranks, then rebuild data/index.json and feed.xml.
      Prints a JSON summary (counts, dropped ids, headlines) for the run's final report.

  python3 scripts/publish_day.py study [--today YYYY-MM-DD]
      Print the next unit of data/study/curriculum.json (the first one no other day has used), as JSON.

  python3 scripts/publish_day.py github data/github/trending.json
      Validate and normalize the GitHub Trending dashboard (a snapshot replaced every day):
      one entry per repository, ranked 1..15 within the daily, weekly and monthly lists.
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DAYS = DATA / "days"
FEED = ROOT / "feed.xml"
CURRICULUM = DATA / "study" / "curriculum.json"
SITE_URL = "https://meteor0108.github.io/ai-trend-radar/"
KST = timezone(timedelta(hours=9))

PAPER_SOURCES = {"alphaxiv", "hf", "hftrend", "arxiv"}
NEWS_SOURCES = {"geeknews", "hn", "openai", "anthropic", "deepmind", "meta", "nvidia", "google"}
ALL_SOURCES = PAPER_SOURCES | NEWS_SOURCES | {"github", "arxivcv"}  # the last two only as failed-source keys
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
PERIODS = ("daily", "weekly", "monthly")
MAX_REPOS = 15
ID_RE = re.compile(r"^(p-\d{4}\.\d{4,5}|gn-\d+|hn-\d+|(openai|anthropic|deepmind|meta|nvidia|google)-[a-z0-9][a-z0-9-]{0,119})$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CODE_RE = re.compile(r"^https://(github|gitlab)\.com/[\w.-]+/[\w.-]+/?$")
SHOW = {"paper": 5, "news": 10}  # shown before "더보기", overall and per platform
PER_SOURCE = {"paper": 10, "news": 15}  # items to collect per platform
MAX_TOTAL = {"paper": 14, "news": 80}
LANES = ("spatial", "robotics", "trending")
# papers of each lane guaranteed among the headline papers, when the day has that many
HEAD_MIN = {"spatial": 2, "robotics": 2}
FEED_ITEMS = 60
WHEN_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})$")


def https(v):
    return v if isinstance(v, str) and v.startswith("https://") else None


def text(v, limit=600):
    return v.strip()[:limit] if isinstance(v, str) and v.strip() else None


def when(v):
    """Normalize a source timestamp to KST ISO seconds, or keep a bare YYYY-MM-DD. None if unusable."""
    if not isinstance(v, str):
        return None
    v = v.strip()
    if DATE_RE.match(v):
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            return None
        return v
    m = WHEN_RE.match(v)
    if not m:
        # RSS pubDate, e.g. "Wed, 30 Sep 2026 10:30:00 GMT"
        try:
            t = parsedate_to_datetime(v)
        except (TypeError, ValueError):
            return None
        if t is None or t.tzinfo is None or t > datetime.now(timezone.utc) + timedelta(hours=1):
            return None
        return t.astimezone(KST).isoformat(timespec="seconds")
    hms = m.group(2) if m.group(2).count(":") == 2 else m.group(2) + ":00"
    tz = "+00:00" if m.group(3) == "Z" else m.group(3)
    if ":" not in tz:
        tz = tz[:3] + ":" + tz[3:]
    try:
        t = datetime.fromisoformat(f"{m.group(1)}T{hms}{tz}")
    except ValueError:
        return None
    if t > datetime.now(timezone.utc) + timedelta(hours=1):
        return None
    return t.astimezone(KST).isoformat(timespec="seconds")


def day_files():
    return sorted((p for p in DAYS.glob("*.json") if DATE_RE.match(p.stem)), key=lambda p: p.stem)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def clean_item(raw, warnings):
    """Return a normalized item, or None (with a warning) if a required field is bad."""
    if not isinstance(raw, dict):
        warnings.append("item is not an object")
        return None
    iid = raw.get("id")
    if not isinstance(iid, str) or not ID_RE.match(iid):
        warnings.append(f"bad id: {iid!r}")
        return None
    kind = raw.get("kind")
    if kind not in ("paper", "news") or (kind == "paper") != iid.startswith("p-"):
        warnings.append(f"{iid}: kind must be 'paper' for p- ids and 'news' otherwise")
        return None
    allowed = PAPER_SOURCES if kind == "paper" else NEWS_SOURCES
    source = raw.get("source")
    if source not in allowed:
        warnings.append(f"{iid}: source {source!r} not in {sorted(allowed)}")
        return None
    title, url, one = text(raw.get("title"), 300), https(raw.get("url")), text(raw.get("oneLine"), 300)
    if not (title and url and one):
        warnings.append(f"{iid}: title, https url and oneLine are required")
        return None

    item = {"id": iid, "kind": kind, "source": source}
    sources = [s for s in raw.get("sources") or [] if s in allowed]
    item["sources"] = list(dict.fromkeys([source] + sources))
    if kind == "paper":
        item["lane"] = raw.get("lane") if raw.get("lane") in LANES else "trending"
        venue = text(raw.get("venue"), 40)
        if venue:
            item["venue"] = venue
    item["rank"] = raw.get("rank") if isinstance(raw.get("rank"), int) else 999
    ranks = raw.get("ranks") if isinstance(raw.get("ranks"), dict) else {}
    item["ranks"] = {s: ranks[s] for s in item["sources"] if isinstance(ranks.get(s), int)}
    published = when(raw.get("published"))
    if published:
        item["published"] = published
    elif raw.get("published") is not None:
        warnings.append(f"{iid}: unusable published {raw.get('published')!r} (dropped the field)")
    else:
        warnings.append(f"{iid}: missing published")
    item["title"] = title
    item["url"] = url
    for key in ("image", "figureUrl", "altUrl", "discussUrl"):
        if https(raw.get(key)):
            item[key] = raw[key]
    urls = raw.get("sourceUrls") if isinstance(raw.get("sourceUrls"), dict) else {}
    urls = {s: urls[s] for s in item["sources"] if https(urls.get(s))}
    if urls:
        item["sourceUrls"] = urls
    if kind == "paper" and CODE_RE.match(str(raw.get("codeUrl") or "")):
        item["codeUrl"] = raw["codeUrl"].rstrip("/")
        if isinstance(raw.get("codeStars"), int) and raw["codeStars"] >= 0:
            item["codeStars"] = raw["codeStars"]
    elif raw.get("codeUrl"):
        warnings.append(f"{iid}: codeUrl must be a github.com or gitlab.com repository URL (dropped the field)")
    if isinstance(raw.get("score"), (int, float)):
        item["score"] = raw["score"]
    if text(raw.get("scoreLabel"), 60):
        item["scoreLabel"] = text(raw["scoreLabel"], 60)
    item["oneLine"] = one
    bullets = []
    for b in raw.get("bullets") or []:
        if isinstance(b, dict) and text(b.get("text")):
            bullets.append({"label": text(b.get("label"), 10) or "", "text": text(b["text"])})
    item["bullets"] = bullets[:3]
    if kind == "paper":
        flow = [text(s, 80) for s in raw.get("flow") or [] if text(s, 80)]
        if len(flow) >= 2:
            item["flow"] = flow[:5]
    item["keywords"] = list(dict.fromkeys(k.strip() for k in raw.get("keywords") or [] if isinstance(k, str) and k.strip()))[:4]
    item["addedAt"] = raw.get("addedAt") if isinstance(raw.get("addedAt"), str) else datetime.now(KST).isoformat(timespec="seconds")
    return item


def curriculum():
    try:
        return [u for u in read_json(CURRICULUM).get("units") or [] if isinstance(u, dict) and u.get("id")]
    except (OSError, ValueError) as e:
        print(f"warning: cannot read {CURRICULUM.name}: {e}", file=sys.stderr)
        return []


def used_units(skip_date=None):
    """Curriculum unit id -> the day that published it."""
    used = {}
    for p in day_files():
        if p.stem == skip_date:
            continue
        try:
            unit = (read_json(p).get("study") or {}).get("unit")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(unit, str):
            used.setdefault(unit, p.stem)
    return used


def cmd_study(args):
    units, used = curriculum(), used_units(args.today)
    nxt = next((u for u in units if u["id"] not in used), None)
    print(json.dumps({"next": nxt, "done": len([u for u in units if u["id"] in used]), "total": len(units)}, ensure_ascii=False, indent=1))


def clean_study(raw, date, paper_ids, warnings):
    """Validate the day's study unit; titles, links and references come from the curriculum, not the day file."""
    if not isinstance(raw, dict):
        return None
    units = {u["id"]: u for u in curriculum()}
    uid = raw.get("unit")
    if uid not in units:
        warnings.append(f"study: unknown unit {uid!r} (dropped the study section)")
        return None
    other = used_units(date).get(uid)
    if other:
        warnings.append(f"study: unit {uid} was already published on {other} (dropped the study section)")
        return None
    unit = units[uid]

    def part(src, keys, n_bullets):
        src = src if isinstance(src, dict) else {}
        one = text(src.get("oneLine"), 300)
        if not one:
            return None
        out = {**{k: unit[keys][k] for k in unit[keys]}, "oneLine": one, "bullets": []}
        for b in src.get("bullets") or []:
            if isinstance(b, dict) and text(b.get("text"), 900):
                out["bullets"].append({"label": text(b.get("label"), 10) or "", "text": text(b["text"], 900)})
        out["bullets"] = out["bullets"][:n_bullets]
        return out

    concept = part(raw.get("concept"), "concept", 4)
    classic = part(raw.get("classic"), "classic", 4)
    if not (concept and classic):
        warnings.append(f"study: concept and classic both need a oneLine (dropped the study section)")
        return None
    formulas = []
    for f in (raw.get("concept") or {}).get("formulas") or []:
        if isinstance(f, dict) and text(f.get("expr"), 240):
            formulas.append({"expr": text(f["expr"], 240), "note": text(f.get("note"), 300) or ""})
    if formulas:
        concept["formulas"] = formulas[:3]
    related = [i for i in (raw.get("concept") or {}).get("related") or [] if i in paper_ids]
    if related:
        concept["related"] = list(dict.fromkeys(related))[:3]
    return {"unit": uid, "track": unit.get("track"), "concept": concept, "classic": classic}


def cmd_seen(args):
    files = [p for p in day_files() if p.stem != args.today]
    ids, terms = [], Counter()
    for p in files:
        try:
            day = read_json(p)
        except (OSError, ValueError) as e:
            print(f"warning: cannot read {p.name}: {e}", file=sys.stderr)
            continue
        ids += [i.get("id") for i in day.get("items") or [] if isinstance(i, dict)]
    for p in files[-args.days:]:
        try:
            day = read_json(p)
        except (OSError, ValueError):
            continue
        for i in day.get("items") or []:
            terms.update(k for k in (i.get("keywords") or []) if isinstance(k, str))
    print(json.dumps({"ids": sorted(set(filter(None, ids))), "recentKeywords": [t for t, _ in terms.most_common(40)]}, ensure_ascii=False, indent=1))


def cmd_publish(args):
    path = Path(args.file).resolve()
    date = path.stem
    if not DATE_RE.match(date):
        sys.exit(f"error: file name must be YYYY-MM-DD.json, got {path.name}")
    try:
        raw = read_json(path)
    except (OSError, ValueError) as e:
        sys.exit(f"error: cannot parse {path}: {e}")
    if raw.get("date") not in (None, date):
        sys.exit(f"error: 'date' field {raw.get('date')!r} does not match file name {date}")

    earlier = set()
    for p in day_files():
        if p.stem == date:
            continue
        try:
            earlier.update(i.get("id") for i in read_json(p).get("items") or [] if isinstance(i, dict))
        except (OSError, ValueError):
            pass

    warnings, dropped, seen, papers, news, invalid = [], [], set(), [], [], 0
    for r in raw.get("items") or []:
        item = clean_item(r, warnings)
        if not item:
            invalid += 1
            continue
        if item["id"] in earlier or item["id"] in seen:
            dropped.append(item["id"])
            continue
        seen.add(item["id"])
        (papers if item["kind"] == "paper" else news).append(item)

    per_source = {}
    papers = rerank(papers, "paper", per_source, warnings)
    news = rerank(news, "news", per_source, warnings)
    if not papers and not news:
        for w in warnings:
            print("warning:", w, file=sys.stderr)
        sys.exit("error: no valid items left to publish")

    study = clean_study(raw.get("study"), date, {i["id"] for i in papers}, warnings)

    keywords = []
    for k in raw.get("keywords") or []:
        if isinstance(k, dict) and text(k.get("term"), 40):
            keywords.append({"term": text(k["term"], 40), "note": text(k.get("note"), 200) or ""})
    day = {
        "date": date,
        "generatedAt": raw.get("generatedAt") if isinstance(raw.get("generatedAt"), str) else datetime.now(KST).isoformat(timespec="seconds"),
        "keywords": keywords[:5],
        "failed": [s for s in raw.get("failed") or [] if s in ALL_SOURCES],
        "items": papers + news,
    }
    if study:
        day["study"] = study
    write_json(path, day)
    rebuild_index()
    rebuild_feed()

    for w in warnings:
        print("warning:", w, file=sys.stderr)
    top = papers[:2] + news[:1] if papers else news[:3]
    print(json.dumps({
        "date": date,
        "papers": len(papers),
        "news": len(news),
        "perSource": per_source,
        "dropped": dropped,
        "invalid": invalid,
        "warnings": len(warnings),
        "failed": day["failed"],
        "study": study["unit"] if study else None,
        "headlines": [{"title": i["title"], "oneLine": i["oneLine"]} for i in top],
        "url": f"{SITE_URL}#{date}",
    }, ensure_ascii=False, indent=1))


def rerank(group, kind, per_source, warnings):
    """Order by overall rank (1 = headline), then number each platform's items by their rank on that platform."""
    group = sorted(group, key=lambda i: i["rank"])[:MAX_TOTAL[kind]]
    if kind == "paper":
        # The headline papers include up to HEAD_MIN[lane] papers of each interest lane: those slots are
        # reserved, the remaining ones go to whichever paper comes next. The order within the headline is kept.
        need = {}
        for lane, n in HEAD_MIN.items():
            per_source[lane] = sum(i["lane"] == lane for i in group)
            need[lane] = min(per_source[lane], n)
        free = SHOW[kind] - sum(need.values())
        head, rest = [], []
        for i in group:
            if len(head) < SHOW[kind] and need.get(i["lane"], 0) > 0:
                need[i["lane"]] -= 1
                head.append(i)
            elif len(head) < SHOW[kind] and free > 0:
                free -= 1
                head.append(i)
            else:
                rest.append(i)
        group = head + rest
    for n, item in enumerate(group, 1):
        item["rank"] = n
    for s in sorted({s for i in group for s in i["sources"]}):
        members = sorted((i for i in group if s in i["sources"]), key=lambda i: (i["ranks"].get(s, 10**6), i["rank"]))
        for n, item in enumerate(members, 1):
            item["ranks"][s] = n
        per_source[s] = len(members)
        if len(members) > PER_SOURCE[kind]:
            warnings.append(f"{s}: {len(members)} items, more than the {PER_SOURCE[kind]} per platform")
    return group


def rebuild_index():
    days = []
    for p in reversed(day_files()):
        try:
            d = read_json(p)
        except (OSError, ValueError) as e:
            print(f"warning: skipping {p.name} in index: {e}", file=sys.stderr)
            continue
        items = [i for i in d.get("items") or [] if isinstance(i, dict)]
        entry = {
            "date": p.stem,
            "counts": {"paper": sum(i.get("kind") == "paper" for i in items), "news": sum(i.get("kind") == "news" for i in items)},
            "keywords": d.get("keywords") or [],
            "failed": d.get("failed") or [],
        }
        st = d.get("study") if isinstance(d.get("study"), dict) else None
        if st and isinstance(st.get("unit"), str):
            # lets the site list every published unit without loading each day file
            entry["study"] = {"unit": st["unit"], "track": st.get("track"),
                              "concept": str((st.get("concept") or {}).get("title", "")), "classic": str((st.get("classic") or {}).get("title", ""))}
        days.append(entry)
    write_json(DATA / "index.json", {"updated": datetime.now(KST).isoformat(timespec="seconds"), "days": days})


def rebuild_feed():
    entries = []
    for p in reversed(day_files()):
        try:
            d = read_json(p)
        except (OSError, ValueError):
            continue
        pub = datetime.strptime(p.stem, "%Y-%m-%d").replace(hour=8, tzinfo=KST)
        for i in d.get("items") or []:
            # the feed carries only the headline picks shown before "더보기"
            if isinstance(i, dict) and isinstance(i.get("rank"), int) and i["rank"] <= SHOW.get(i.get("kind"), 0):
                entries.append((pub, i))
        if len(entries) >= FEED_ITEMS:
            break
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "<channel>",
        "<title>AI 트렌드 레이더</title>",
        f"<link>{SITE_URL}</link>",
        "<description>매일 고른 AI 논문과 뉴스의 한국어 요약</description>",
        "<language>ko</language>",
        f"<lastBuildDate>{format_datetime(datetime.now(KST))}</lastBuildDate>",
    ]
    for pub, i in entries[:FEED_ITEMS]:
        tag = "논문" if i.get("kind") == "paper" else "뉴스"
        out += [
            "<item>",
            f"<title>{escape('[' + tag + '] ' + str(i.get('title', '')))}</title>",
            f"<link>{escape(str(i.get('url', SITE_URL)))}</link>",
            f"<guid isPermaLink=\"false\">{escape(str(i.get('id', '')))}</guid>",
            f"<pubDate>{format_datetime(pub)}</pubDate>",
            f"<description>{escape(str(i.get('oneLine', '')))}</description>",
            "</item>",
        ]
    out += ["</channel>", "</rss>", ""]
    with open(FEED, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))


def cmd_github(args):
    """Normalize the GitHub Trending dashboard file: one entry per repository, ranked per period."""
    path = Path(args.file).resolve()
    try:
        raw = read_json(path)
    except (OSError, ValueError) as e:
        sys.exit(f"error: cannot parse {path}: {e}")
    warnings, repos, seen = [], [], set()
    for r in raw.get("repos") or []:
        name = r.get("repo") if isinstance(r, dict) else None
        if not isinstance(name, str) or not REPO_RE.match(name):
            warnings.append(f"bad repo: {name!r}")
            continue
        if name.lower() in seen:
            warnings.append(f"{name}: listed twice (kept the first)")
            continue
        one = text(r.get("oneLine"), 300)
        if not one:
            warnings.append(f"{name}: oneLine is required")
            continue
        periods = {}
        for p in PERIODS:
            v = (r.get("periods") or {}).get(p)
            if isinstance(v, dict) and isinstance(v.get("rank"), int):
                periods[p] = {"rank": v["rank"]}
                if isinstance(v.get("gained"), int) and v["gained"] >= 0:
                    periods[p]["gained"] = v["gained"]
        if not periods:
            warnings.append(f"{name}: needs a rank in at least one of {PERIODS}")
            continue
        seen.add(name.lower())
        item = {"id": "gh-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), "repo": name, "url": f"https://github.com/{name}"}
        if text(r.get("description"), 300):
            item["description"] = text(r["description"], 300)
        if text(r.get("language"), 30):
            item["language"] = text(r["language"], 30)
        if isinstance(r.get("stars"), int) and r["stars"] >= 0:
            item["stars"] = r["stars"]
        item["periods"] = periods
        created = when(r.get("created"))
        if created:
            item["created"] = created
        else:
            warnings.append(f"{name}: missing or unusable created")
        item["oneLine"] = one
        item["bullets"] = [text(b) for b in r.get("bullets") or [] if text(b)][:3]
        item["keywords"] = list(dict.fromkeys(k.strip() for k in r.get("keywords") or [] if isinstance(k, str) and k.strip()))[:4]
        repos.append(item)

    counts = {}
    for p in PERIODS:
        members = sorted((i for i in repos if p in i["periods"]), key=lambda i: i["periods"][p]["rank"])
        for n, item in enumerate(members, 1):
            if n > MAX_REPOS:
                del item["periods"][p]
            else:
                item["periods"][p]["rank"] = n
        counts[p] = min(len(members), MAX_REPOS)
    repos = [i for i in repos if i["periods"]]
    if not repos:
        for w in warnings:
            print("warning:", w, file=sys.stderr)
        sys.exit("error: no valid repositories left to publish")
    repos.sort(key=lambda i: tuple(i["periods"].get(p, {}).get("rank", 999) for p in PERIODS))
    write_json(path, {"updated": datetime.now(KST).isoformat(timespec="seconds"), "repos": repos})
    for w in warnings:
        print("warning:", w, file=sys.stderr)
    print(json.dumps({"repos": len(repos), "perPeriod": counts, "warnings": len(warnings)}, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seen")
    s.add_argument("--today", default=None)
    s.add_argument("--days", type=int, default=14)
    s.set_defaults(fn=cmd_seen)
    p = sub.add_parser("publish")
    p.add_argument("file")
    p.set_defaults(fn=cmd_publish)
    st = sub.add_parser("study")
    st.add_argument("--today", default=None)
    st.set_defaults(fn=cmd_study)
    g = sub.add_parser("github")
    g.add_argument("file")
    g.set_defaults(fn=cmd_github)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
