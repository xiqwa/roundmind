#!/usr/bin/env python3
"""HLTV pro CS2 demo downloader for RoundMind -- fully automatic.

Discovery (no manual link copying):
  --recent N / --team NAME / --event KEYWORD : real browser (Playwright)
      opens HLTV results pages and collects match URLs.
  --liquipedia PAGE : Liquipedia public API lists the event matches
      (|hltv=<match id> in wikitext); no browser needed for discovery.
Download: the same real browser opens each match page, waits for the
normal Cloudflare browser check to pass, clicks "Demo download" and
saves the archive. No captcha solving / proxy / fingerprint tricks.
Legacy modes (--demo-url/--links-file/--html-file/match URLs) still work.

Downloads are polite: one at a time, delay between requests, normal
User-Agent, retries with backoff, skip files that already exist.
Archives (.rar/.zip/.gz) are extracted and .dem files filtered by map.
RAR extraction needs 7z or unrar on PATH; zip/gz work natively.
"""
import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
DEMO_LINK_RE = re.compile(r"(?:https?://(?:www\.)?hltv\.org)?(/download/demo/\d+)")
MATCH_ID_RE = re.compile(r"/matches/(\d+)/")
DEFAULT_MAPS = ["inferno", "mirage", "dust2", "nuke"]
MAP_ALIASES = {"dust2": ["dust2", "d2"], "inferno": ["inferno"],
               "mirage": ["mirage"], "nuke": ["nuke"]}


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.geturl(), resp.read()


def is_cloudflare(status, body):
    text = body[:2000].decode("utf-8", "ignore").lower()
    return status in (403, 503) and ("just a moment" in text or "cloudflare" in text)


def extract_demo_links(html):
    seen, links = set(), []
    for m in DEMO_LINK_RE.finditer(html):
        url = "https://www.hltv.org" + m.group(1)
        if url not in seen:
            seen.add(url)
            links.append(url)
    return links


def links_from_match_url(url, delay):
    time.sleep(delay)
    try:
        status, _final, body = fetch(url)
    except urllib.error.HTTPError as e:
        body = e.read() if hasattr(e, "read") else b""
        if is_cloudflare(e.code, body):
            raise SystemExit(
                "HLTV returned a Cloudflare challenge (HTTP %d). Direct "
                "script access is blocked; do not retry in a loop.\n"
                "Use instead: open the match in your browser, save the page "
                "(Ctrl+S) and pass --html-file, or copy the 'Demo download' "
                "link and pass --demo-url / --links-file." % e.code)
        raise SystemExit("HTTP %d fetching match page" % e.code)
    except (urllib.error.URLError, ConnectionError) as e:
        raise SystemExit(
            "Connection blocked/reset by HLTV (%s) -- likely Cloudflare "
            "anti-bot. Do not retry in a loop.\nUse --html-file (save the "
            "match page in your browser) or --demo-url / --links-file." % e)
    if is_cloudflare(status, body):
        raise SystemExit("Cloudflare challenge page; use --html-file or --demo-url.")
    return extract_demo_links(body.decode("utf-8", "ignore"))


def download(url, dest, delay, retries=3):
    if dest.exists() and dest.stat().st_size > 0:
        print("skip (exists):", dest.name)
        return dest
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        time.sleep(delay)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as resp:
                final = resp.geturl()
                # HLTV redirects /download/demo/<id> to the CDN archive;
                # keep the server-provided filename when available.
                cd = resp.headers.get("Content-Disposition", "")
                m = re.search(r'filename="?([^";]+)"?', cd)
                if m and dest.suffix == ".bin":
                    dest = dest.with_name(Path(m.group(1)).name)
                    if dest.exists():
                        print("skip (exists):", dest.name)
                        return dest
                    part = dest.with_suffix(dest.suffix + ".part")
                with open(part, "wb") as fh:
                    shutil.copyfileobj(resp, fh, length=1024 * 256)
            part.replace(dest)
            print("downloaded:", dest.name, dest.stat().st_size, "bytes <-", final)
            return dest
        except Exception as e:  # noqa: BLE001 - report and retry politely
            print("attempt %d failed for %s: %s" % (attempt, url, e), file=sys.stderr)
            if attempt == retries:
                raise
            time.sleep(delay * attempt * 2)
    return dest


def extract_archive(archive, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    name = archive.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(out_dir)
    elif name.endswith((".gz", ".dem.gz")):
        target = out_dir / archive.name[:-3]
        with gzip.open(archive, "rb") as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    elif name.endswith((".rar", ".7z")):
        tool = shutil.which("7z") or shutil.which("7zz") or shutil.which("unrar")
        if not tool:
            print("RAR archive kept at %s -- install 7-Zip (7z) or unrar to "
                  "extract automatically." % archive, file=sys.stderr)
            return []
        cmd = ([tool, "x", "-y", "-o" + str(out_dir), str(archive)]
               if "7z" in Path(tool).name else
               [tool, "x", "-y", str(archive), str(out_dir) + "/"])
        subprocess.run(cmd, check=True)
    elif name.endswith(".dem"):
        shutil.copy2(archive, out_dir / archive.name)
    else:
        print("unknown archive type, kept as-is:", archive, file=sys.stderr)
        return []
    return sorted(out_dir.rglob("*.dem"))


def map_matches(filename, maps):
    low = filename.lower()
    return any(alias in low for m in maps for alias in MAP_ALIASES.get(m, [m]))


# ---------- automatic discovery ----------
def extract_match_links(html, team=None, event=None):
    """Match URLs from an HLTV results page HTML, optionally filtered."""
    out, seen = [], set()
    for m in re.finditer(r'href="(/matches/(\d+)/([^"]+))"', html):
        url, slug = "https://www.hltv.org" + m.group(1), m.group(3).lower()
        if team and team.lower().replace(" ", "-") not in slug:
            continue
        if event and event.lower().replace(" ", "-") not in slug:
            continue
        if url not in seen:
            seen.add(url); out.append(url)
    return out


def liquipedia_match_urls(page, delay=3.0):
    """HLTV match URLs for a Liquipedia event page, via its public API."""
    import gzip as _gz, urllib.parse
    time.sleep(delay)
    q = urllib.parse.urlencode({"action": "parse", "page": page,
                                "prop": "wikitext", "format": "json"})
    req = urllib.request.Request(
        "https://liquipedia.net/counterstrike/api.php?" + q,
        headers={"User-Agent": "RoundMind/0.1 (github.com/xiqwa/roundmind)",
                 "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(_gz.decompress(resp.read()))
    wt = data["parse"]["wikitext"]["*"]
    ids = list(dict.fromkeys(re.findall(r"\|hltv=(\d+)", wt)))
    return ["https://www.hltv.org/matches/%s/x" % i for i in ids]


def _browser_page(playwright, headless, profile):
    """Persistent real-browser context; system Chrome preferred."""
    kw = dict(headless=headless, accept_downloads=True)
    try:
        ctx = playwright.chromium.launch_persistent_context(
            str(profile), channel="chrome", **kw)
    except Exception:
        ctx = playwright.chromium.launch_persistent_context(str(profile), **kw)
    return ctx, (ctx.pages[0] if ctx.pages else ctx.new_page())


def _goto(page, url, delay):
    time.sleep(delay)
    page.goto(url, timeout=90000, wait_until="domcontentloaded")
    for _ in range(30):  # normal browser check, just wait for it
        if "just a moment" not in page.title().lower():
            return page.content()
        page.wait_for_timeout(2000)
    raise SystemExit("Cloudflare check did not pass in browser for " + url)


def browser_discover(recent, team, event, delay, headless, profile):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("Playwright not installed: pip install playwright "
                         "&& playwright install chromium")
    found, offset = [], 0
    with sync_playwright() as pw:
        ctx, page = _browser_page(pw, headless, profile)
        while len(found) < recent and offset <= 500:
            html = _goto(page, "https://www.hltv.org/results?offset=%d" % offset, delay)
            for u in extract_match_links(html, team, event):
                if u not in found:
                    found.append(u)
            offset += 100
        ctx.close()
    return found[:recent]


def browser_download_demos(match_urls, out, delay, headless, profile):
    """Open each match page in the real browser, click Demo download."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("Playwright not installed: pip install playwright "
                         "&& playwright install chromium")
    archives = []
    with sync_playwright() as pw:
        ctx, page = _browser_page(pw, headless, profile)
        for url in match_urls:
            html = _goto(page, url, delay)
            links = extract_demo_links(html)
            if not links:
                print("no demo on", url); continue
            for link in links:
                dest = out / ("hltv-demo-%s.bin" %
                              hashlib.sha1(link.encode()).hexdigest()[:12])
                if dest.exists() and dest.stat().st_size > 0:
                    print("skip (exists):", dest.name); archives.append(dest); continue
                time.sleep(delay)
                with page.expect_download(timeout=180000) as dl:
                    page.evaluate("u => { location.href = u; }", link)
                download = dl.value
                name = download.suggested_filename or dest.name
                dest = out / Path(name).name
                download.save_as(str(dest))
                print("downloaded:", dest.name, dest.stat().st_size, "bytes")
                archives.append(dest)
        ctx.close()
    return archives


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("match_urls", nargs="*", help="HLTV match page URLs")
    ap.add_argument("--demo-url", action="append", default=[],
                    help="direct demo download URL (repeatable)")
    ap.add_argument("--links-file", help="text file, one demo/match URL per line")
    ap.add_argument("--html-file", action="append", default=[],
                    help="saved match-page HTML file (repeatable)")
    ap.add_argument("--maps", default=",".join(DEFAULT_MAPS),
                    help="comma list, or 'all' (default: %(default)s)")
    ap.add_argument("--out", default=str(Path(__file__).parent / "demos"))
    ap.add_argument("--delay", type=float, default=3.0,
                    help="seconds between requests (default 3)")
    ap.add_argument("--keep-archive", action="store_true")
    ap.add_argument("--recent", type=int, default=0,
                    help="auto-discover N most recent matches (browser)")
    ap.add_argument("--team", help="filter auto-discovery by team name")
    ap.add_argument("--event", help="filter auto-discovery by event keyword")
    ap.add_argument("--liquipedia", help="Liquipedia event page, e.g. EXTREMESLAND/2026")
    ap.add_argument("--limit", type=int, default=0, help="max matches to process")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--discover-only", action="store_true",
                    help="only list discovered match URLs")
    args = ap.parse_args()

    maps = None if args.maps == "all" else [m.strip().lower() for m in args.maps.split(",")]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / ".downloaded.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}

    profile = Path(__file__).parent / ".browser-profile"
    auto_matches = []
    if args.liquipedia:
        auto_matches += liquipedia_match_urls(args.liquipedia, args.delay)
    if args.recent or args.team or args.event or not (
            args.match_urls or args.demo_url or args.links_file
            or args.html_file or args.liquipedia):
        auto_matches += browser_discover(args.recent or 3, args.team,
                                         args.event, args.delay,
                                         args.headless, profile)
    if args.limit:
        auto_matches = auto_matches[:args.limit]
    if auto_matches:
        print("matches:", len(auto_matches))
        for u in auto_matches:
            print(" ", u)
        if args.discover_only:
            return
        archives = browser_download_demos(auto_matches, out, args.delay,
                                          args.headless, profile)
        kept = []
        for archive in archives:
            key = hashlib.sha1(archive.name.encode()).hexdigest()[:12]
            dems = extract_archive(archive, out / key)
            for dem in dems:
                if maps is None or map_matches(dem.name, maps):
                    target = out / dem.name
                    if not target.exists():
                        shutil.copy2(dem, target)
                    kept.append(str(target)); print("kept:", target.name)
                else:
                    print("filtered out (map):", dem.name)
            if not args.keep_archive and dems:
                archive.unlink(missing_ok=True)
        print("done. kept .dem files:", len(kept))
        return
    demo_links = list(args.demo_url)
    for html_file in args.html_file:
        demo_links += extract_demo_links(Path(html_file).read_text(errors="ignore"))
    urls = list(args.match_urls)
    if args.links_file:
        urls += [ln.strip() for ln in Path(args.links_file).read_text().splitlines()
                 if ln.strip() and not ln.startswith("#")]
    for url in urls:
        if "/download/demo/" in url:
            demo_links.append(url)
        else:
            demo_links += links_from_match_url(url, args.delay)

    demo_links = list(dict.fromkeys(demo_links))
    if not demo_links:
        raise SystemExit("No demo links found. The match may have no GOTV demo, "
                         "or the page needs --html-file mode.")
    print("demo links:", len(demo_links))

    kept = []
    for link in demo_links:
        key = hashlib.sha1(link.encode()).hexdigest()[:12]
        if key in state:
            print("skip (already processed):", link)
            continue
        archive = download(link, out / ("hltv-demo-%s.bin" % key), args.delay)
        dems = extract_archive(archive, out / key)
        for dem in dems:
            if maps is None or map_matches(dem.name, maps):
                target = out / dem.name
                if not target.exists():
                    shutil.copy2(dem, target)
                kept.append(str(target))
                print("kept:", target.name)
            else:
                print("filtered out (map):", dem.name)
        if not args.keep_archive and dems:
            archive.unlink(missing_ok=True)
        state[key] = {"link": link, "dems": [d.name for d in dems]}
        state_path.write_text(json.dumps(state, indent=2))
    print("done. kept .dem files:", len(kept))
    for k in kept:
        print(" ", k)


if __name__ == "__main__":
    main()
