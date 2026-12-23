"""color.py: an HDR recording is refused with a command that works, and the final is bt709 in its tags and its pixels.

    bin/test tests.test_color
"""
import contextlib, io, os, shlex, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from vtk import color, ff, layout, postaudio, preset, render, video

BT709 = ff.Color("bt709", "tv", "bt709", "bt709")
SDR = "setparams=colorspace=bt709:range=limited:color_primaries=bt709:color_trc=bt709"
PLAN = [{"s": 0.1, "e": 0.5, "ev": []}, {"s": 0.6, "e": 1.0, "ev": []}]


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class Temp(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)

    def path(self, *p):
        return os.path.join(self.d, *p)

    def camera(self):
        return preset.load(media.tiny_camera_preset(self.path("camera.json"), camera_filter={"mode": "off", "off": ""}))

    def screen(self):
        return preset.merge(preset.load(media.tiny_preset(self.path("screen.json"))),
                            {"camera_filter": {"mode": "off", "off": ""}})


def phone_hdr(path, trc):
    """A 320x240 HDR recording as a phone writes it: 10-bit bt2020, its frames not evenly spaced, the sound starting
    later than the picture, the model in its tags. The picture: 8 gray steps from black to the signal's maximum."""
    ff.run(["-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=1.2", "-itsoffset", "0.2",
            "-f", "lavfi", "-i", "sine=d=1:sample_rate=48000", "-filter_complex",
            "[0:v]format=yuv420p10le,geq=lum='64+876*floor(X/40)/7':cb=512:cr=512,settb=1/600,setpts='20*N+mod(7*N,5)',"
            f"setparams=color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc:range=limited[v]",
            "-map", "[v]", "-map", "1:a", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-metadata", "com.apple.quicktime.model=iPhone 14", "-movflags", "use_metadata_tags", path])
    return path


def packets(path, stream):
    """(time, size) of each packet, in time order."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "packet=pts_time,size",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout
    return sorted((float(t), int(n)) for t, n in (line.split(",")[:2] for line in out.split()))


@media.skip_without_ffmpeg
class Hdr(Temp):
    def refusal(self, rec):
        """What render says about rec, after checking layout says the same with and without --format."""
        with self.assertRaises(render.RenderError) as e:
            quiet(render.render_plan, PLAN, self.camera(), rec, self.path("out"))
        self.assertFalse(os.path.exists(self.path("out")))
        with mock.patch.object(video, "VIDEOS", self.path("videos")):
            for extra in ([], ["--format", "vertical", "--camera-only"]):
                with self.assertRaises(SystemExit) as x:
                    quiet(layout.main, ["--name", "clip", "--video", rec, *extra])
                self.assertIn(color.hdr(rec, ff.probe(rec).color), x.exception.code)
        self.assertFalse(os.path.exists(self.path("videos", "clip", "preset.json")))
        return str(e.exception)

    def check(self, trc, name):
        rec = phone_hdr(self.path("the author's take.mov"), trc)
        with open(rec, "rb") as f: original = f.read()
        said = self.refusal(rec)
        self.assertIn(f"HDR ({name}", said)
        run = lambda: subprocess.run(shlex.split(said.splitlines()[-1]), stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True)
        r = run()
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        with open(rec, "rb") as f: self.assertEqual(f.read(), original)
        sdr = self.path("the author's take-sdr.mov")
        a, b = ff.probe(rec), ff.probe(sdr)
        self.assertEqual((b.w, b.h, b.fps, b.color), (a.w, a.h, a.fps, BT709))
        self.assertEqual([t for t, _ in packets(sdr, "v")], [t for t, _ in packets(rec, "v")])
        self.assertEqual(packets(sdr, "a"), packets(rec, "a"))  # copied, still late
        self.assertEqual(ff.tags(sdr)["com.apple.quicktime.model"], "iPhone 14")
        # the steps: neutral, every one brighter than the last. Clipped instead of tone mapped, the top ones are equal
        px = ff.grab(sdr, 0.5, "scale=8:1:flags=area", (8, 1))
        steps = [px[i:i + 3] for i in range(0, 24, 3)]
        self.assertTrue(all(max(s) - min(s) <= 3 for s in steps), steps)
        self.assertTrue(all(q[1] - p[1] >= 10 for p, q in zip(steps, steps[1:])), steps)
        self.assertTrue(steps[0][1] < 5 and steps[-1][1] > 245, steps)
        with open(sdr, "rb") as f: copy = f.read()
        self.assertNotEqual(run().returncode, 0)  # a second run overwrites nothing
        with open(sdr, "rb") as f: self.assertEqual(f.read(), copy)
        self.assertTrue(quiet(render.render_plan, PLAN, self.camera(), sdr, self.path("out")).final)
        with mock.patch.object(video, "VIDEOS", self.path("videos")):
            self.assertTrue(quiet(layout.main, ["--name", "clip", "--video", sdr, "--format", "vertical",
                                                "--camera-only"]))

    def test_an_hlg_recording(self):
        self.check("arib-std-b67", "HLG")

    def test_a_pq_recording(self):
        self.check("smpte2084", "PQ")


def red(path, matrix, rng, tag="both"):
    """A pure red 320x240 recording stored in matrix and range, with "both" tags, its "range" alone or "none"."""
    tag = f"colorspace={matrix if tag == 'both' else 'unknown'}:range={'unknown' if tag == 'none' else rng}"
    return media.recording(path, d=1.2, video=f"color=c=red:s=320x240:r=30:d=1.2,format=gbrp,scale=out_color_matrix="
                                              f"{matrix}:out_range={rng},format=yuv420p,setparams={tag}")


@media.skip_without_ffmpeg
class Bt709Pixels(Temp):
    """The final's stored values, not only its tags. Red in bt709 limited range is Y 63, Cb 102, Cr 240 (BT.709's
    coefficients, by hand); the same red is 81, 90, 240 in bt601, and 76, 85, 255 in full range."""

    def yuv(self, path, x, y):
        b = ff.run(["-ss", "0.2", "-i", path, "-frames:v", "1", "-vf", f"crop=2:2:{x}:{y}", "-f", "rawvideo",
                    "-pix_fmt", "yuv420p", "-"], binary=True).stdout
        return b[0], b[4], b[5]

    def assertRed(self, path, x, y):
        got = self.yuv(path, x, y)
        self.assertTrue(all(abs(g - w) <= 2 for g, w in zip(got, (63, 102, 240))), got)
        self.assertEqual(ff.probe(path).color, BT709)

    def test_every_matrix_and_range_ends_in_bt709(self):
        for n, (matrix, rng, tag) in enumerate((("bt709", "tv", "both"), ("smpte170m", "tv", "both"),
                                                ("bt470bg", "pc", "both"), ("bt709", "pc", "both"),
                                                ("bt709", "pc", "range"), ("bt709", "tv", "none"))):
            with self.subTest(matrix=matrix, range=rng, tag=tag):
                rec = red(self.path(f"{n}.mov"), matrix, rng, tag)
                self.assertRed(quiet(render.render_plan, PLAN, self.camera(), rec, self.path(f"o{n}")).final, 90, 60)

    def test_a_panel_of_another_matrix(self):
        recs = [red(self.path("709.mov"), "bt709", "tv"), red(self.path("601.mov"), "smpte170m", "tv"),
                red(self.path("untagged.mov"), "bt709", "tv", "none")]
        for n, (rec, panel) in enumerate(((recs[0], recs[1]), (recs[0], recs[2]), (recs[1], recs[0]),
                                          (recs[2], recs[0]))):
            with self.subTest(rec=os.path.basename(rec), panel=os.path.basename(panel)):
                final = quiet(render.render_plan, PLAN, self.screen(), rec, self.path(f"p{n}"), panel=panel).final
                self.assertRed(final, 90, 50); self.assertRed(final, 90, 200)  # the camera, the panel


@media.skip_without_ffmpeg
class SdrPixelsUnchanged(Temp):
    """The joined final's decoded frames, with color.py's filters and with none ("null"), for a bt709 recording."""
    PLAN = [{"s": 0.1, "e": 0.6, "ev": [[0, 0.4, "Um {dois}"]]},
            {"s": 0.8, "e": 1.4, "ev": [[0, 0.5, "três"]], "j": [0.2, "slide"]},
            {"s": 1.5, "e": 1.9, "ev": [], "z": 1.1, "blur_rec": [[1.6, 1.8, 160, 0, 160, 120]]}]

    def both(self, P, rec, plan, **opts):
        """Renders with the filters (its result is returned) and without, and compares the finals frame by frame."""
        new = quiet(render.render_plan, plan, P, rec, self.path("new"), clean_video=self.path("clean.mp4"), **opts)
        with mock.patch.object(color, "TAG", "null"), mock.patch.object(color, "to_bt709", lambda c: "null"):
            old = quiet(render.render_plan, plan, P, rec, self.path("old"), **opts)
        self.assertNotEqual(ff.probe(old.final).color, BT709)  # the patch did remove them
        self.assertEqual(ff.probe(new.final).color, BT709)
        a, b = ff.frames(new.final), ff.frames(old.final)
        self.assertGreater(len({f.crc for f in a}), 10)  # a moving picture
        self.assertEqual(a, b)
        return new

    def test_camera_and_slide_through_to_the_mp4(self):
        rec = media.recording(self.path("rec.mov"), d=2.5, video=f"testsrc2=s=320x240:r=30:d=2.5,{SDR}")
        r = self.both(self.screen(), rec, self.PLAN)
        self.assertEqual(ff.probe(r.clean).color, BT709)
        mp4 = self.path("final.mp4")
        quiet(postaudio.run, r.final, mp4, {"chain": "off", "loudnorm": {"TP": -1.5}, "bitrate": "160k"})
        self.assertEqual(ff.probe(mp4).color, BT709)
        self.assertEqual([f.crc for f in ff.frames(mp4)], [f.crc for f in ff.frames(r.final)])

    def test_panel(self):
        rec = media.recording(self.path("rec.mov"), d=2.5, video=f"testsrc2=s=320x240:r=30:d=2.5,{SDR}")
        panel = media.recording(self.path("panel.mov"), d=2, video=f"testsrc=s=320x300:r=30:d=2,format=yuv420p,{SDR}")
        self.both(self.screen(), rec, [dict(c, j=None) for c in self.PLAN], panel=panel)

    def test_camera_only(self):
        """Also with no tags at all, which is accepted: the picture's pixels stay."""
        for name, tag in (("tagged", "," + SDR), ("untagged", "")):
            with self.subTest(name):
                rec = media.recording(self.path(name + ".mov"), d=2.5, video=f"testsrc2=s=320x240:r=30:d=2.5{tag}")
                self.both(self.camera(), rec, [dict(c, ev=[], j=None) for c in self.PLAN])


if __name__ == "__main__":
    unittest.main()
