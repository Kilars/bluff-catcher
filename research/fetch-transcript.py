import json, pathlib, shutil, subprocess, sys

# Fetches a video's English captions with yt-dlp and writes raw/<id>.txt under
# coaching-transcripts/, in the format dedup-captions.py reads.
# Usage: python3 research/fetch-transcript.py VIDEO_ID
# Prints one status line and exits with:
#   0 OK            raw/<id>.txt written (the line gives the word count)
#   2 NOSUBS        the video exists but has no English captions (permanent)
#   3 UNAVAILABLE   private, members-only or removed (permanent)
#   1 ERROR         yt-dlp failed for another reason (network, throttling): retry
BASE = pathlib.Path(__file__).resolve().parent / "coaching-transcripts"
YTDLP = shutil.which("yt-dlp") or str(pathlib.Path.home() / ".local/bin/yt-dlp")
BLOCK_MS = 30_000
PERMANENT = ("private video", "video is unavailable", "members-only", "members only", "video unavailable",
             "has been removed", "account associated with this video has been terminated")

def clock(ms):
    s = ms // 1000
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"

def pick(files):
    rank = {"en": 0, "en-US": 1, "en-GB": 2, "en-orig": 3}
    return min(files, key=lambda p: rank.get(p.name.split(".")[-2], 9))

def blocks(events):
    out, start, words = [], None, []
    for ev in events:
        text = "".join(s.get("utf8", "") for s in ev.get("segs") or []).replace("\n", " ").strip()
        if not text:
            continue
        t = ev.get("tStartMs", 0)
        if start is None:
            start = t
        elif t - start >= BLOCK_MS:
            out.append(f"[{clock(start)}] {' '.join(words)}")
            start, words = t, []
        words.extend(text.split())
    if words:
        out.append(f"[{clock(start)}] {' '.join(words)}")
    return out

def main(vid):
    tmp = BASE / "subs" / vid
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    cmd = [YTDLP, "--skip-download", "--write-subs", "--write-auto-subs",
           "--sub-langs", "en,en-US,en-GB,en-orig", "--sub-format", "json3",
           "--print-to-file", "%(title)s\t%(duration)s", str(tmp / "meta.tsv"),
           "--no-warnings", "--quiet", "-o", str(tmp / "%(id)s.%(ext)s"),
           f"https://www.youtube.com/watch?v={vid}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"ERROR {vid}: yt-dlp timed out"); return 1
    if r.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        msg = (r.stderr.strip().splitlines() or ["no output"])[-1]
        if any(p in msg.lower() for p in PERMANENT):
            print(f"UNAVAILABLE {vid}: {msg}"); return 3
        print(f"ERROR {vid}: {msg}"); return 1
    subs = sorted(tmp.glob(f"{vid}.*.json3"))
    if not subs:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"NOSUBS {vid}: no English captions"); return 2
    title, _, dur = (tmp / "meta.tsv").read_text(encoding="utf-8").strip().partition("\t")
    events = json.loads(pick(subs).read_text(encoding="utf-8")).get("events", [])
    body = blocks(events)
    n = sum(len(b.split()) - 1 for b in body)
    dur_s = clock(int(float(dur)) * 1000) if dur.replace(".", "").isdigit() else "?"
    header = [f"# Transcript: {title}", "",
              f"Source video: https://www.youtube.com/watch?v={vid}",
              f"Language: en · Duration: {dur_s} · Words: {n}",
              "Fetched with yt-dlp (YouTube captions)", "", "## Transcript"]
    raw = BASE / "raw" / f"{vid}.txt"
    raw.write_text("\n".join(header) + "\n" + "\n\n".join(body) + "\n", encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"OK {vid}: words={n} title={title!r}")
    return 0

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__ or "usage: fetch-transcript.py VIDEO_ID"); sys.exit(64)
    sys.exit(main(sys.argv[1]))
