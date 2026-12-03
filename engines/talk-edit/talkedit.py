"""Talk Edit: re-edit a recorded talk (talking head + optional extra sources) into a tight
social cut with word-synced captions and motion graphics.

    py talkedit.py new <project> <video> [<video> ...] [--keys m,f] [--size 1080x1920]
    py talkedit.py transcribe <project> [--model medium.en]
    (agent writes <project>/plan.py from transcripts/*.txt; see README)
    py talkedit.py preview <project>          audio-only cut + transcript of it, read before cutting
    py talkedit.py jointest <project> <key> <start> <end> [<start> <end> ...]
    py talkedit.py cut <project>              base video + edit.json (one re-encode)
    py talkedit.py render <project> [--frames a-b]
    py talkedit.py master <project> [--music file] [--music-vol 0.05]

<project> is a folder path, or a bare name under engines/talk-edit/projects/.
"""
import hashlib, json, os, re, runpy, shutil, subprocess, sys, wave
from pathlib import Path

import numpy as np

ENGINE = Path(__file__).resolve().parent


def _resolve_ffmpeg():
    # same rule as apps/server/cutlab/config.py (separate venv, so mirrored): CUTLAB_FFMPEG wins,
    # else the ffmpeg next to ffprobe, because another package can put an old ffmpeg first on PATH
    if os.environ.get("CUTLAB_FFMPEG"):
        return os.environ["CUTLAB_FFMPEG"]
    probe = shutil.which("ffprobe")
    sib = probe and Path(probe).with_name("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    return str(sib) if sib and sib.exists() else (shutil.which("ffmpeg") or "ffmpeg")


FF = _resolve_ffmpeg()
ASSETS = Path(os.environ.get("ALLTRON_ASSETS") or Path.home() / "assets")  # production-assets clone
MAXGAP = 0.40           # silences longer than this inside a kept range are squeezed out
FPSDEF = 30


# ---------------------------------------------------------------- project
def project_dir(arg):
    p = Path(arg)
    return p.resolve() if (p.is_absolute() or len(p.parts) > 1) else ENGINE / "projects" / arg


def load_project(d):
    f = d / "project.json"
    if not f.exists():
        sys.exit(f"not a talk-edit project (no project.json): {d}")
    return json.loads(f.read_text(encoding="utf-8"))


def cmd_new(d, videos, keys=None, size="1080x1920"):
    keys = keys.split(",") if keys else ["m"] + [chr(ord("a") + i) for i in range(len(videos) - 1)]
    if len(keys) != len(videos) or any(not re.fullmatch(r"[A-Za-z]+", k) for k in keys):
        sys.exit("--keys: one letters-only key per video, e.g. --keys m,f")
    w, h = (int(x) for x in size.lower().split("x"))
    (d / "audio").mkdir(parents=True, exist_ok=True)
    srcs = {}
    for i, (k, v) in enumerate(zip(keys, videos)):
        v = Path(v).resolve()
        if not v.exists():
            sys.exit(f"missing video: {v}")
        wav = d / "audio" / f"{k}.wav"
        run([FF, "-v", "error", "-y", "-i", str(v), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
        srcs[k] = {"video": str(v), "wav": str(wav), "gain": 1.0, "punch_in": i == 0}
    proj = {"sources": srcs, "width": w, "height": h}
    (d / "project.json").write_text(json.dumps(proj, indent=1), encoding="utf-8")
    print(f"project {d}\nsources: {', '.join(srcs)}  (first source gets punch-in zooms; edit project.json to change)")


def cmd_transcribe(d, model="medium.en"):
    from faster_whisper import WhisperModel
    proj = load_project(d)
    (d / "transcripts").mkdir(exist_ok=True)
    m = WhisperModel(model, device="cpu", compute_type="int8")
    for k, s in proj["sources"].items():
        out = d / "transcripts" / f"{k}.json"
        if out.exists():
            print(f"{k}: already transcribed"); continue
        res = transcribe(m, s["wav"])
        out.write_text(json.dumps(res, indent=1), encoding="utf-8")
        write_txt(res, d / "transcripts" / f"{k}.txt", k)
        print(f"{k}: {sum(len(x['words']) for x in res)} words")


def transcribe(model, path):
    segs, _ = model.transcribe(str(path), word_timestamps=True, vad_filter=False, beam_size=5, language="en")
    return [{"start": s.start, "end": s.end, "text": s.text.strip(),
             "words": [{"w": w.word, "s": w.start, "e": w.end, "p": w.probability} for w in s.words]} for s in segs]


def write_txt(res, path, key=""):
    # one line per segment, every word with its start time so the planner can quote exact anchors
    lines = [f"[{key}{s['start']:.2f}-{s['end']:.2f}] " + " ".join(f"{w['w'].strip()}@{w['s']:.2f}" for w in s["words"]) for s in res]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_plan(d):
    for name in ("plan.py", "plan.json"):
        f = d / name
        if f.exists():
            return runpy.run_path(str(f)) if name.endswith(".py") else json.loads(f.read_text(encoding="utf-8"))
    sys.exit(f"no plan.py or plan.json in {d} (see README: Writing the plan)")


# ---------------------------------------------------------------- the cut
def read_wav(path):
    w = wave.open(str(path))
    sr = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    if w.getnchannels() > 1:
        a = a.reshape(-1, w.getnchannels()).mean(1)
    return a, sr


def envelope(a, sr):
    hop = sr // 100
    return np.sqrt((a[: len(a) // hop * hop].reshape(-1, hop) ** 2).mean(1))  # RMS per 10 ms


def quietest(env, lo, hi, prefer):
    """Quietest 10 ms frame in [lo, hi], nearest the nominal edge (whisper edges are off by up to 0.2 s)."""
    i0, i1 = max(0, int(lo * 100)), min(len(env) - 1, int(hi * 100))
    if i1 <= i0:
        return prefer
    seg = env[i0:i1 + 1]
    cand = np.flatnonzero(seg <= seg.min() * 1.15 + 1)
    best = cand[np.argmin(np.abs(i0 + cand - prefer * 100))]
    return (i0 + best) / 100


def plan_segments(words, envs, plan, fps=FPSDEF):
    """KEEP ranges -> frame-aligned (start, end, out_time, key) pieces plus the output-time words.

    words: {key: [ {w, s, e}, ... ]} in source order. envs: {key: RMS envelope}.
    A KEEP (key, a, b) keeps every whole word whose START is in [a, b] (never by end time:
    that silently drops a range's last word). Pieces split at silences > MAXGAP and around DROPs.
    """
    W = {k: [dict(w, src=k, i=i) for i, w in enumerate(ws)] for k, ws in words.items()}
    drop = {(k, round(t, 2)) for k, t in plan.get("DROP", [])}
    hits = set()

    def is_drop(w):
        for dt in (0, 0.01, -0.01):
            key = (w["src"], round(w["s"] + dt, 2))
            if key in drop:
                hits.add(key); return True
        return False

    first = next(iter(W))
    pieces = []
    for item in plan["KEEP"]:
        src, a, b = item if len(item) == 3 else (first, *item)
        if src not in W:
            sys.exit(f"KEEP uses unknown source key {src!r}")
        ws = [w for w in W[src] if a - 0.03 <= w["s"] <= b and not is_drop(w)]
        if not ws:
            print(f"warning: KEEP {src} {a}-{b} matched no words"); continue
        cur = [ws[0]]
        for w in ws[1:]:
            if w["s"] - cur[-1]["e"] > MAXGAP or w["i"] != cur[-1]["i"] + 1:
                pieces.append(cur); cur = []
            cur.append(w)
        pieces.append(cur)
    missing = {x for x in drop if any(s == x[0] and a - 0.03 <= x[1] <= b for s, a, b in
                                      [(i if len(i) == 3 else (first, *i)) for i in plan["KEEP"]])} - hits
    if missing:
        sys.exit(f"DROP entries inside a KEEP range matched no word: {sorted(missing)}")

    start_at = {(k, round(w, 2)): v for k, w, v in plan.get("START_AT", [])}
    segs, out_words, t = [], [], 0.0
    for p in pieces:
        k = p[0]["src"]; ws = W[k]; i0, i1 = p[0]["i"], p[-1]["i"]
        pw = ws[i0 - 1] if i0 > 0 else None
        nw = ws[i1 + 1] if i1 + 1 < len(ws) else None
        lo = max(p[0]["s"] - 0.18, (pw["s"] + pw["e"]) / 2 if pw else 0)
        s = quietest(envs[k], lo, p[0]["s"] + 0.02, p[0]["s"] - 0.04)
        s = start_at.get((k, round(p[0]["s"], 2)), s)          # verified-by-jointest overrides
        hi = min(p[-1]["e"] + 0.25, (nw["s"] + nw["e"]) / 2 if nw else p[-1]["e"] + 0.25)
        e = quietest(envs[k], p[-1]["e"] - 0.02, hi, p[-1]["e"] + 0.06)
        s, e = round(s * fps) / fps, round(e * fps) / fps     # frame-aligned: audio and video pieces match
        segs.append((s, e, t, k))
        for w in p:
            out_words.append({"w": w["w"].strip(), "s": round(w["s"] - s + t, 3), "e": round(w["e"] - s + t, 3),
                              "_k": k, "_t": w["s"]})
        t += e - s
    return segs, out_words, t


def to_out(x, segs, dur):
    """'@m123.4' = source time on key m -> output time; numbers are already output time."""
    if isinstance(x, str) and x.startswith("@"):
        m = re.fullmatch(r"@([A-Za-z]+)(-?[\d.]+)", x)
        if not m:
            raise ValueError(f"bad anchor {x!r}, use @<key><seconds> like @m12.5")
        k, v = m.group(1), float(m.group(2))
        for s, e, o, sk in segs:
            if sk == k and s <= v <= e:
                return round(v - s + o, 3)
        nxt = [o for s, e, o, sk in segs if sk == k and s >= v]
        return round(nxt[0] if nxt else dur, 3)
    if x == "END":
        return round(dur, 3)
    return float(x)


def seg_hash(segs):
    return hashlib.sha1(json.dumps([[k, round(s, 3), round(e, 3)] for s, e, o, k in segs]).encode()).hexdigest()[:12]


def build(d):
    proj, plan = load_project(d), load_plan(d)
    fps = proj.get("fps", FPSDEF)
    words, envs = {}, {}
    for k, s in proj["sources"].items():
        tf = d / "transcripts" / f"{k}.json"
        if not tf.exists():
            sys.exit(f"source {k} is not transcribed yet: run transcribe")
        words[k] = [w for seg in json.loads(tf.read_text(encoding="utf-8")) for w in seg["words"]]
        envs[k] = envelope(*read_wav(s["wav"]))
    segs, out_words, dur = plan_segments(words, envs, plan, fps)
    (d / "segments.json").write_text(json.dumps([[k, round(s, 3), round(e, 3), round(o, 3)] for s, e, o, k in segs]))
    return proj, plan, segs, out_words, dur


def cmd_preview(d, model="medium.en"):
    """Assemble the cut as audio only (seconds, not the 25-min video cut), then transcribe it.
    READ preview.txt: whisper drops words and smudges joins; only the cut's own transcript shows it."""
    proj, plan, segs, _, dur = build(d)
    A = {k: read_wav(s["wav"]) for k, s in proj["sources"].items()}
    out = []
    for s, e, o, k in segs:
        a, sr = A[k]
        x = a[int(s * sr):int(e * sr)].copy() * proj["sources"][k].get("gain", 1.0)
        f = int(0.015 * sr)
        if len(x) > 2 * f:
            x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
        out.append(x)
    sr = next(iter(A.values()))[1]
    y = np.clip(np.concatenate(out), -32768, 32767).astype(np.int16)
    with wave.open(str(d / "preview.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())
    from faster_whisper import WhisperModel
    res = transcribe(WhisperModel(model, device="cpu", compute_type="int8"), d / "preview.wav")
    (d / "preview.json").write_text(json.dumps({"segments_hash": seg_hash(segs), "transcript": res}, indent=1), encoding="utf-8")
    write_txt(res, d / "preview.txt")
    print(f"{len(segs)} pieces, {dur:.1f}s -> read {d / 'preview.txt'}")


def cmd_jointest(d, key, times, model="medium.en"):
    """Transcribe short source windows to pick a clean cut point; record the winner in START_AT."""
    from faster_whisper import WhisperModel
    proj = load_project(d)
    a, sr = read_wav(proj["sources"][key]["wav"])
    a = a / 32768
    m = WhisperModel(model, device="cpu", compute_type="int8")
    pad = np.zeros(int(0.3 * sr), np.float32)
    for i in range(0, len(times) - 1, 2):
        s, e = float(times[i]), float(times[i + 1])
        segs, _ = m.transcribe(np.concatenate([pad, a[int(s * sr):int(e * sr)], pad]), beam_size=5, language="en")
        print(f"{s:.2f}-{e:.2f}: {' '.join(x.text.strip() for x in segs)}", flush=True)


def caption_words(d, plan, segs, out_words):
    """Caption words: from the preview transcript when it matches this cut (exactly what is heard)."""
    pf = d / "preview.json"
    if pf.exists():
        pv = json.loads(pf.read_text(encoding="utf-8"))
        if pv.get("segments_hash") == seg_hash(segs):
            words = [{"w": w["w"].strip(), "s": round(w["s"], 3), "e": round(w["e"], 3), "_k": "", "_t": -1}
                     for seg in pv["transcript"] for w in seg["words"]]
            toks = [w["w"].lower().strip(".,?!") for w in words]
            for pat, rep in plan.get("PHRASE_FIXES", []):  # "a b" -> "X|Y" word by word; "" hides a word
                pat = pat.split(); n = len(pat); parts = rep.split("|")
                for i in range(len(toks) - n + 1):
                    if toks[i:i + n] == pat:
                        for j in range(n):
                            words[i + j]["w"] = parts[j] if j < len(parts) else ""
                        toks[i:i + n] = ["#"] * n
            print(f"captions: preview transcript ({len(words)} words)")
            return words, True
        print("warning: preview.json is from an older cut; captions use source words. Rerun preview.")
    else:
        print("warning: no preview yet; captions use source words. Run preview for exact captions.")
    return out_words, False


def cmd_cut(d, nocut=False):
    proj, plan, segs, out_words, dur = build(d)
    fps, W, H = proj.get("fps", FPSDEF), proj["width"], proj["height"]
    words, from_preview = caption_words(d, plan, segs, out_words)

    hl = {h.lower() for h in plan.get("HL", [])}
    fixes = dict(plan.get("FIXES", []))
    for w in words:
        if re.search(r"[.!?]$", w["w"]):
            w["br"] = True                                   # sentence end breaks the caption group
        w["w"] = re.sub(r"^[,.]+|[,.!]+$", "", w["w"])
        k = w["w"].lower().strip(".,?!")
        if k in fixes:
            w["w"] = fixes[k]
        if re.sub(r"[^a-z0-9']", "", w["w"].lower()) in hl:
            w["hl"] = True
    if not from_preview:
        for k, tt, txt in plan.get("FIXAT", []):            # one mis-heard source word -> text
            hit = [w for w in words if w["_k"] == k and abs(w["_t"] - tt) < 0.02]
            if not hit:
                sys.exit(f"FIXAT matched no kept word: {k} {tt}")
            hit[0]["w"] = txt
    words = [{x: v for x, v in w.items() if not x.startswith("_")} for w in words if w["w"]]

    zooms = []                                              # alternate framing hides jump cuts
    for i, (s, e, o, k) in enumerate(segs):
        scale = plan.get("ZOOMS", [1.0, 1.12, 1.05, 1.16])[i % 4] if proj["sources"][k].get("punch_in") else 1.0
        zooms.append({"s": round(o, 3), "e": round(o + e - s, 3), "scale": scale, "y": 0})

    pub = d / "public"
    pub.mkdir(exist_ok=True)
    overlays = []
    for ov in plan.get("OVERLAYS", []):
        ov = dict(ov)
        ov["s"], ov["e"] = to_out(ov["s"], segs, dur), to_out(ov["e"], segs, dur)
        if "at" in ov:
            ov["at"] = [round(to_out(x, segs, dur) - ov["s"], 3) for x in ov["at"]]
        if ov["t"] in ("image", "video") and not (pub / ov["src"]).exists():
            sys.exit(f"overlay file missing: {pub / ov['src']} (put b-roll under public/)")
        overlays.append(ov)
    sfx = []
    for x in plan.get("SFX", []):
        sfx.append({"s": to_out(x["s"], segs, dur), "src": stage_asset(pub, "sfx", x["src"]), "vol": x.get("vol", 0.5)})
    edit = {"durationFrames": int(round(dur * fps)), "fps": fps, "width": W, "height": H, "words": words,
            "zooms": zooms, "overlays": overlays, "sfx": sfx, "theme": plan.get("THEME", {})}
    (d / "edit.json").write_text(json.dumps({"edit": edit, "base": "talk-cut.mp4"}, indent=1), encoding="utf-8")
    print(f"{len(segs)} pieces, {dur:.1f}s, {len(overlays)} overlays, {len(sfx)} sfx -> edit.json")
    if nocut:
        return

    fc, ins, inputs = [], [], []
    keys = list(proj["sources"])
    for k in keys:
        inputs += ["-i", proj["sources"][k]["video"]]
    for i, (s, e, o, k) in enumerate(segs):
        n, g = keys.index(k), proj["sources"][k].get("gain", 1.0)
        fc.append(f"[{n}:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=increase,"
                  f"crop={W}:{H},setsar=1,fps={fps}[v{i}]")
        fc.append(f"[{n}:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,aresample=48000,volume={g},"
                  f"afade=t=in:d=0.015,afade=t=out:st={e - s - 0.02:.3f}:d=0.02[a{i}]")
        ins.append(f"[v{i}][a{i}]")
    fc.append("".join(ins) + f"concat=n={len(segs)}:v=1:a=1[vc][ac];[vc]format=yuv420p[vo]")
    (d / "cut.fc").write_text(";\n".join(fc), encoding="utf-8")
    run([FF, "-v", "error", "-y", *inputs, "-filter_complex_script", str(d / "cut.fc"), "-map", "[vo]", "-map", "[ac]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         str(pub / "talk-cut.mp4")])
    print("base cut ->", pub / "talk-cut.mp4")


def stage_asset(pub, kind, src):
    """Plan names a file under public/, or one from the shared production-assets library
    (e.g. 'whoosh/whoosh-01.mp3' -> assets/sfx/whoosh/whoosh-01.mp3), copied into public/<kind>/."""
    if (pub / src).exists():
        return src
    lib = ASSETS / kind / src
    if not lib.exists():
        sys.exit(f"{kind} file not found in public/ or {lib}")
    dst = pub / kind / Path(src).name
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(lib, dst)
    return f"{kind}/{Path(src).name}"


# ---------------------------------------------------------------- render + master
def cmd_render(d, frames=None):
    rem = ENGINE / "remotion"
    if not (rem / "node_modules").exists():
        sys.exit("Remotion dependencies missing: run scripts\\setup.ps1 (or npm ci in engines/talk-edit/remotion)")
    if not (d / "public" / "talk-cut.mp4").exists() or not (d / "edit.json").exists():
        sys.exit("run cut first")
    (d / "out").mkdir(exist_ok=True)
    out = d / "out" / ("talk-render.mp4" if not frames else f"talk-render-{frames}.mp4")
    npx = shutil.which("npx.cmd") or shutil.which("npx") or "npx"
    args = [npx, "remotion", "render", "src/index.ts", "TalkEdit", str(out), f"--props={d / 'edit.json'}",
            f"--public-dir={d / 'public'}", "--concurrency=2", "--gl=angle", "--image-format=jpeg", "--crf=18",
            "--timeout=120000"]
    if frames:
        args.append(f"--frames={frames}")
    run(args, cwd=rem)
    print("render ->", out)


def duration(path):
    r = subprocess.run([FF, "-i", str(path)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def cmd_master(d, music=None, music_vol=0.05):
    """Two-pass loudnorm to -14 LUFS; writes a no-music master and, with --music, a music master.
    Music goes in here, not in the composition, so the no-music variant costs nothing."""
    src = d / "out" / "talk-render.mp4"
    if not src.exists():
        sys.exit("run render first")
    ln = "loudnorm=I=-14:TP=-2.0:LRA=11"
    dur = duration(src)

    def master(name, graph, extra):
        m = subprocess.run([FF, "-hide_banner", "-i", str(src), *extra, "-filter_complex", graph + f",{ln}:print_format=json[o]",
                            "-map", "[o]", "-f", "null", "-"], capture_output=True, text=True).stderr
        j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
        ln2 = (f"{ln}:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
               f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
        out = d / "out" / name
        run([FF, "-v", "error", "-y", "-i", str(src), *extra, "-filter_complex", graph + f",{ln2},aresample=48000[o]",
             "-map", "0:v", "-map", "[o]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out)])
        print("master ->", out)

    master("final-no-music.mp4", "[0:a]anull", [])
    if music:
        mp = Path(music) if Path(music).exists() else ASSETS / "music" / music
        if not mp.exists():
            sys.exit(f"music not found: {music} (path, or a file under {ASSETS / 'music'})")
        master("final.mp4", f"[1:a]volume={music_vol},afade=t=in:d=1.5,afade=t=out:st={max(0, dur - 2.5):.2f}:d=2.5[m];"
                            "[0:a][m]amix=inputs=2:duration=first:normalize=0", ["-stream_loop", "-1", "-i", str(mp)])


def run(args, cwd=None):
    r = subprocess.run(args, cwd=cwd)
    if r.returncode:
        sys.exit(f"command failed ({r.returncode}): {' '.join(map(str, args[:4]))} ...")


def opt(args, name, default=None):
    if name in args:
        i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    return default


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        sys.exit(__doc__)
    cmd, d, rest = argv[0], project_dir(argv[1]), list(argv[2:])
    model = opt(rest, "--model", "medium.en")
    if cmd == "new":
        keys, size = opt(rest, "--keys"), opt(rest, "--size", "1080x1920")
        cmd_new(d, rest, keys, size)
    elif cmd == "transcribe":
        cmd_transcribe(d, model)
    elif cmd == "preview":
        cmd_preview(d, model)
    elif cmd == "jointest":
        cmd_jointest(d, rest[0], rest[1:], model)
    elif cmd == "cut":
        cmd_cut(d, nocut="--nocut" in rest)
    elif cmd == "render":
        cmd_render(d, opt(rest, "--frames"))
    elif cmd == "master":
        cmd_master(d, opt(rest, "--music"), float(opt(rest, "--music-vol", "0.05")))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
