"""Benchmark of a long horizontal video (#112): a synthetic recording (testsrc2 at 1920x1080, 30 fps, with speech from
macOS `say`) run through the whole flow, timing each step: transcribe, cuts, the 540p preview of each chapter, the
whole preview, the final render and postaudio. Not a unit test (minutes long, needs `say` and the Parakeet model);
run it by hand after a change to render.py's speed and compare with the ceiling in README.md ("Long videos").

    .venv/bin/python tests/bench_long.py [--minutes 15] [--chapters 5] [--jobs N] [--dir FOLDER]

Everything goes to --dir (default: a temp folder, deleted at the end): the video folder is that absolute path, never
videos/.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPICS = ["the build pipeline", "the test suite", "the cache", "the release notes", "the database migration",
          "the error budget", "the review queue", "the deploy script"]
SAY = ("Today we look at {t}. First, open the settings and find the section about {t}. "
       "Um, this part is easy to miss. The default works for most projects, so leave it alone at first. "
       "When {t} gets slow, measure before you change anything. Write the number down. [[slnc 900]] "
       "Then change one thing at a time and measure again. If the number did not move, undo the change. "
       "Let me start over. If the number did not move, undo the change and try the next idea. [[slnc 1400]] ")


def run(*cmd):
    """Runs a toolkit script with this Python; returns its wall time (s). Exits on failure with its output."""
    t = time.time()
    r = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{' '.join(cmd)} failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return time.time() - t


def recording(folder, minutes):
    """speech.aiff from `say` (looping the topics until `minutes`), then rec.mp4: testsrc2 1920x1080 30 fps + it."""
    words = int(minutes * 180)  # `say`'s pace with these pauses: about 180 words a minute
    text, n = [], 0
    while sum(len(x.split()) for x in text) < words:
        text.append(SAY.format(t=TOPICS[n % len(TOPICS)])); n += 1
    speech = os.path.join(folder, "speech.aiff")
    subprocess.run(["say", "-o", speech, " ".join(text)], check=True)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", speech],
                               capture_output=True, text=True, check=True).stdout)
    rec = os.path.join(folder, "rec.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=1920x1080:r=30:d={dur:.3f}",
                    "-i", speech, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-shortest", rec], check=True)
    return rec, dur


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--chapters", type=int, default=5)
    ap.add_argument("--jobs", type=int, help="render.py --jobs (default: render.py's)")
    ap.add_argument("--dir", help="work folder, kept (default: a temp folder, deleted)")
    a = ap.parse_args()
    folder = os.path.abspath(a.dir) if a.dir else tempfile.mkdtemp()
    os.makedirs(folder, exist_ok=True)
    v = os.path.join(folder, "talk"); os.makedirs(v, exist_ok=True)
    jobs = ["--jobs", str(a.jobs)] if a.jobs else []
    times = {}
    try:
        t = time.time(); rec, dur = recording(folder, a.minutes); times["synthetic recording"] = time.time() - t
        with open(os.path.join(v, "preset.json"), "w") as f:
            json.dump({"base": os.path.join(ROOT, "presets/youtube-horizontal.json"), "canvas": {"fps": 30}}, f)
        with open(os.path.join(v, "edit.json"), "w") as f:
            json.dump({"chapters": [{"at": round(k * dur / a.chapters, 1), "title": f"Part {k + 1}"}
                                    for k in range(a.chapters)]}, f)
        times["transcribe"] = run("src/vtk/transcribe_words.py", "--video", rec, "--name", v)
        times["cuts"] = run("src/vtk/cuts.py", "--video", rec, "--name", v)
        for k in range(1, a.chapters + 1):
            times[f"preview, chapter {k}"] = run("src/vtk/render.py", "--name", v, "--video", rec, "--preview",
                                                 "--chapter", str(k), *jobs)
        times["preview, whole (chapters cached)"] = run("src/vtk/render.py", "--name", v, "--video", rec, "--preview",
                                                        *jobs)
        times["final render"] = run("src/vtk/render.py", "--name", v, "--video", rec, *jobs)
        times["final render again (all cached)"] = run("src/vtk/render.py", "--name", v, "--video", rec, *jobs)
        times["postaudio"] = run("src/vtk/postaudio.py", "--name", v)
        with open(os.path.join(v, "plan.json")) as f: plan = json.load(f)
        final = sum(c["e"] - c["s"] for c in plan)
        print(f"recording {dur / 60:.1f} min -> final {final / 60:.1f} min, {len(plan)} pieces, {a.chapters} chapters")
        for k, s in times.items():
            print(f"  {k:34s} {s:7.1f} s")
    finally:
        if not a.dir: shutil.rmtree(folder)


if __name__ == "__main__":
    main()
