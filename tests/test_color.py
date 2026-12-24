"""color.py: an HDR recording is refused with a command that works, and the final is bt709 in its tags and its pixels.

    bin/test tests.test_color
"""
import contextlib, io, os, shlex, shutil, signal, struct, subprocess, sys, tempfile, time, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from PIL import Image
from vtk import color, ff, layout, look, postaudio, preset, render, video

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


TOP = {"arib-std-b67": 1.0, "smpte2084": 0.7518}  # the signal of 1000 nits: BT.2100 HLG's maximum, ST 2084's formula


UNEVEN = "if(lt(N,12),20*N,if(lt(N,24),240+25*(N-12),540+12*(N-24)))"  # 1/600 s: 30 fps, a drop to 24, a burst at 50


def phone_hdr(path, trc, sound=("aac",), rate="30", times=UNEVEN):
    """A 320x240 HDR recording of 36 frames as a phone writes it: 10-bit bt2020, frame n at times (an expression of N,
    in a phone's 1/600 s ticks), the sound starting later than the picture, the model in its tags. The picture: 8 gray
    steps from black to 1000 nits."""
    ff.run(["-y", "-f", "lavfi", "-i", f"color=c=black:s=320x240:r={rate}:d=2", "-itsoffset", "0.2",
            "-f", "lavfi", "-i", "aevalsrc=0.3*sin(2*PI*440*t):d=1:s=48000", "-filter_complex",
            f"[0:v]format=yuv420p10le,geq=lum='64+{876 * TOP[trc]:.1f}*floor(X/40)/7':cb=512:cr=512,"
            f"settb=1/600,setpts='{times}',"
            f"setparams=color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc:range=limited[v]",
            "-map", "[v]", "-map", "1:a", "-frames:v", "36", "-fps_mode", "passthrough", "-enc_time_base", "1/600",
            "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", *sound, "-metadata", "com.apple.quicktime.model=iPhone 14", "-movflags", "use_metadata_tags", path])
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
        run = lambda: subprocess.run(shlex.split(said.splitlines()[-1]), cwd=ROOT, stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True)
        r = run()
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        with open(rec, "rb") as f: self.assertEqual(f.read(), original)
        sdr = self.path("the author's take-sdr.mov")
        a, b = ff.probe(rec), ff.probe(sdr)
        self.assertEqual((b.w, b.h, round(b.fps), b.color), (a.w, a.h, round(a.fps), BT709))
        times = [t for t, _ in packets(rec, "v")]
        self.assertEqual({round((q - p) * 600) for p, q in zip(times, times[1:])}, {20, 25, 12})  # truly uneven
        self.assertEqual([t for t, _ in packets(sdr, "v")], times)
        self.assertEqual(packets(sdr, "a"), packets(rec, "a"))  # copied, still late
        self.assertEqual(ff.tags(sdr)["com.apple.quicktime.model"], "iPhone 14")
        # the steps: neutral, every one brighter than the last. Clipped instead of tone mapped, the top ones are equal
        px = ff.grab(sdr, 0.5, "scale=8:1:flags=area", (8, 1))
        steps = [px[i:i + 3] for i in range(0, 24, 3)]
        self.assertTrue(all(max(s) - min(s) <= 3 for s in steps), steps)
        self.assertTrue(all(q[1] - p[1] >= 5 for p, q in zip(steps, steps[1:])), steps)
        self.assertTrue(steps[0][1] < 5 and steps[-1][1] > 245, steps)
        self.assertFalse(os.path.exists(sdr + ".part"))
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

    def test_pq_colours_land_where_macos_puts_them(self):
        """Known colours at 203-nit white, in a PQ file with no mastering metadata, against what macOS 27's avconvert
        (Preset1920x1080) made of the same patches."""
        want = {(128, 128, 128): (128, 128, 128), (255, 255, 255): (231, 231, 231), (241, 194, 150): (240, 192, 148),
                (198, 134, 96): (199, 134, 97), (110, 66, 44): (110, 66, 45)}  # gray, white, 3 skins: sRGB -> macOS

        def signal2084(rgb):  # bt709 display light (gamma 2.4) at 203 nits -> bt2020 (BT.2087) -> ST 2084, 16 bits
            r, g, b = ((v / 255) ** 2.4 * 203 / 10000 for v in rgb)
            out = []
            for m in ((.6274, .3293, .0433), (.0691, .9195, .0114), (.0164, .0880, .8956)):
                y = (m[0] * r + m[1] * g + m[2] * b) ** (1305 / 8192)
                out.append(round(65535 * ((107 / 128 + 2413 / 128 * y) / (1 + 2392 / 128 * y)) ** (2523 / 32)))
            return struct.pack("<3H", *out)
        raw, rec = self.path("patches.rgb"), self.path("pq.mov")
        with open(raw, "wb") as f: f.write(b"".join(signal2084(c) * 64 for c in want) * 64 * 3)
        ff.run(["-y", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{64 * len(want)}x64", "-r", "30", "-i", raw, "-vf",
                "scale=out_color_matrix=bt2020nc:out_range=limited,format=yuv420p10le,setparams=color_primaries=bt2020:"
                "color_trc=smpte2084:colorspace=bt2020nc:range=limited", "-c:v", "libx264", "-crf", "5", rec])
        px = ff.grab(color.make_sdr(rec), 0, "scale=5:1:flags=area", (5, 1))
        for i, (srgb, mac) in enumerate(want.items()):
            got = tuple(px[3 * i:3 * i + 3])
            self.assertTrue(all(abs(g - m) <= 4 for g, m in zip(got, mac)), (srgb, got, mac))

    # what follows is the same for both transfers: PQ, whose conversion ffmpeg sets up faster

    def test_sound_mov_cannot_hold_is_decoded_without_loss(self):
        rec = phone_hdr(self.path("rec.mkv"), "smpte2084", sound=("flac", "-sample_fmt", "s32"))  # 24-bit
        with self.assertRaises(ff.FFmpegError):  # the ffmpeg in use does refuse it
            ff.run(["-y", "-i", rec, "-map", "0:a", "-c", "copy", self.path("refused.mov")])
        sdr = color.make_sdr(rec)
        pcm = lambda f: ff.run(["-i", f, "-map", "0:a:0", "-c:a", "pcm_s24le", "-f", "s24le", "-"], binary=True).stdout
        self.assertGreater(len(set(pcm(rec)[::3])), 100)  # the low byte is used: 16 bits would lose it
        self.assertEqual(pcm(sdr), pcm(rec))
        self.assertAlmostEqual(packets(sdr, "a")[0][0], packets(rec, "a")[0][0], delta=0.001)
        self.assertEqual(len(packets(sdr, "v")), 36)

    def test_the_copy_has_the_recordings_rate(self):
        """Frame times that wobble by a tick or two, as a phone's: layout.py writes the nominal rate for the copy, and
        render.py takes it."""
        for n, (rate, ticks, want) in enumerate((("30", "20*N", 30), ("60000/1001", "round(10.01*N)", 60))):
            with self.subTest(rate=rate), mock.patch.object(video, "VIDEOS", self.path("videos")):
                sdr = color.make_sdr(phone_hdr(self.path(f"r{n}.mov"), "smpte2084", rate=rate,
                                               times=f"{ticks}+mod(7*N,3)"))
                quiet(layout.main, ["--name", f"r{n}", "--video", sdr, "--format", "horizontal", "--camera-only"])
                P = preset.load(self.path("videos", f"r{n}", "preset.json"))
                self.assertEqual(P["canvas"]["fps"], want)
                final = quiet(render.render_plan, [{"s": 0.1, "e": 0.5, "ev": []}], P, sdr, self.path(f"o{n}"),
                              scale=0.25).final
                self.assertEqual((ff.probe(final).fps, len(ff.frames(final))), (want, round(0.4 * want)))

    @unittest.skipIf(getattr(os, "geteuid", lambda: 0)() == 0, "root writes anywhere")
    def test_a_folder_it_cannot_write_to_is_an_error_message(self):
        rec = phone_hdr(self.path("rec.mov"), "smpte2084")
        os.chmod(self.d, 0o555); self.addCleanup(os.chmod, self.d, 0o755)  # runs before setUp's rmtree
        with self.assertRaisesRegex(SystemExit, "color: can't write .*Permission denied"):
            quiet(color.main, ["--video", rec])

    def test_the_loser_of_two_runs_started_together_says_so(self):
        rec = phone_hdr(self.path("rec.mov"), "smpte2084")

        def beaten(path, **k):  # the other run makes its .part between this one's remove and open
            with open(path, "w") as f: f.write("other")
        with mock.patch.object(os, "remove", beaten), self.assertRaisesRegex(SystemExit, "color: another run"):
            quiet(color.main, ["--video", rec])
        with open(self.path("rec-sdr.mov.part")) as f: self.assertEqual(f.read(), "other")

    def test_a_stopped_copy_is_never_taken_for_a_finished_one(self):
        rec = phone_hdr(self.path("rec.mov"), "smpte2084")
        sdr, part, slow = self.path("rec-sdr.mov"), self.path("rec-sdr.mov.part"), self.path("bin")
        os.mkdir(slow)  # an ffmpeg that takes 12 s over the 1.2 s recording, to be stopped halfway
        with open(os.path.join(slow, "ffmpeg"), "w") as f:
            f.write(f'#!/bin/sh\nexec {shlex.quote(shutil.which("ffmpeg"))} -readrate 0.1 "$@"\n')
        os.chmod(os.path.join(slow, "ffmpeg"), 0o755)
        for sig, left in ((signal.SIGTERM, False), (signal.SIGKILL, True)):  # the shell's timeout; a hard kill
            with self.subTest(sig=sig.name):
                p = subprocess.Popen([sys.executable, os.path.join(ROOT, "src/vtk/color.py"), "--video", rec],
                                     env={**os.environ, "PATH": slow + os.pathsep + os.environ["PATH"]},
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                end = time.time() + 30  # until ffmpeg has written its first bytes: then it is encoding
                size = lambda: os.path.getsize(part) if os.path.exists(part) else 0
                while not size() and p.poll() is None and time.time() < end: time.sleep(0.02)
                self.assertGreater(size(), 0)
                if sig == signal.SIGTERM: p.terminate()
                else:  # the script first: were ffmpeg gone before it, it would clean up
                    p.kill(); p.wait(30); os.killpg(p.pid, sig)
                self.assertNotEqual(p.wait(30), 0)
                self.assertEqual((os.path.exists(sdr), os.path.exists(part)), (False, left))
        self.assertEqual(color.make_sdr(rec), sdr)  # the retry
        self.assertEqual(len(ff.frames(sdr)), len(ff.frames(rec)))
        self.assertFalse(os.path.exists(part))

    def test_a_failed_encode_leaves_nothing_and_says_so(self):
        """ffmpeg itself stopped (a signal, a full disk) exits with an error after closing a valid, shorter file."""
        rec, run = phone_hdr(self.path("rec.mov"), "smpte2084"), ff.run

        def short(args, **k):
            r = run(args, **k)
            if args[-1].endswith(".part"): raise ff.FFmpegError("ffmpeg failed (exit 255)")
            return r
        with mock.patch.object(ff, "run", short), self.assertRaisesRegex(color.CopyError, "exit 255"):
            color.make_sdr(rec)
        self.assertEqual(os.listdir(self.d), ["rec.mov"])

    def test_two_runs_at_once_never_name_the_others_file(self):
        rec, run = phone_hdr(self.path("rec.mov"), "smpte2084"), ff.run
        part = self.path("rec-sdr.mov.part")

        def replaced(args, **k):  # a second run starts while this one encodes: it makes its own .part
            r = run(args, **k)
            if args[-1] == part:
                with open(self.path("other"), "w") as f: f.write("half")
                os.replace(self.path("other"), part)
            return r
        with mock.patch.object(ff, "run", replaced), self.assertRaisesRegex(color.CopyError, "another run"):
            color.make_sdr(rec)
        self.assertFalse(os.path.exists(self.path("rec-sdr.mov")))
        with open(part) as f: self.assertEqual(f.read(), "half")


def red(path, matrix, rng, tag="both", pix="yuv420p"):
    """A pure red 320x240 recording stored in matrix and range, with "both" tags, its "range" alone or "none"."""
    tag = f"colorspace={matrix if tag == 'both' else 'unknown'}:range={'unknown' if tag == 'none' else rng}"
    ff.run(["-y", "-f", "lavfi", "-i", "color=c=red:s=320x240:r=30:d=1.2", "-f", "lavfi", "-i",
            "sine=d=1.2:sample_rate=48000", "-vf", f"format=gbrp,scale=out_color_matrix={matrix}:out_range={rng},"
            f"format={pix},setparams={tag}", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", path])
    return path


@media.skip_without_ffmpeg
class Bt709Pixels(Temp):
    """The final's stored values, not only its tags. Red in bt709 limited range is Y 63, Cb 102, Cr 240 (BT.709's
    coefficients, by hand); the same red is 81, 90, 240 in bt601, and 76, 85, 255 in full range."""

    def yuv(self, path, x, y, t=0.2):
        b = ff.run(["-ss", str(t), "-i", path, "-frames:v", "1", "-vf", f"crop=2:2:{x}:{y}", "-f", "rawvideo",
                    "-pix_fmt", "yuv420p", "-"], binary=True).stdout
        return b[0], b[4], b[5]

    def assertRed(self, path, x, y, t=0.2):
        got = self.yuv(path, x, y, t)
        self.assertTrue(all(abs(g - w) <= 2 for g, w in zip(got, (63, 102, 240))), got)
        self.assertEqual(ff.probe(path).color, BT709)

    def test_every_matrix_and_range_ends_in_bt709(self):
        for n, (matrix, rng, tag, pix) in enumerate((
                ("bt709", "tv", "both", "yuv420p"), ("smpte170m", "tv", "both", "yuv420p"),
                ("bt470bg", "pc", "both", "yuv420p"), ("bt709", "pc", "both", "yuv420p"),
                ("bt709", "pc", "both", "yuv420p10le"),  # 8-bit full range has its own pixel format, 10-bit has not
                ("bt709", "pc", "range", "yuv420p"), ("bt709", "tv", "none", "yuv420p"))):
            with self.subTest(matrix=matrix, range=rng, tag=tag, pix=pix):
                rec = red(self.path(f"{n}.mov"), matrix, rng, tag, pix)
                self.assertRed(quiet(render.render_plan, PLAN[:1], self.camera(), rec, self.path(f"o{n}")).final, 90, 60)

    def test_a_panel_of_another_matrix(self):
        recs = [red(self.path("709.mov"), "bt709", "tv"), red(self.path("601.mov"), "smpte170m", "tv"),
                red(self.path("untagged.mov"), "bt709", "tv", "none")]
        for n, (rec, panel) in enumerate(((recs[0], recs[1]), (recs[0], recs[2]), (recs[1], recs[0]),
                                          (recs[2], recs[0]))):
            with self.subTest(rec=os.path.basename(rec), panel=os.path.basename(panel)):
                final = quiet(render.render_plan, PLAN[:1], self.screen(), rec, self.path(f"p{n}"), panel=panel).final
                self.assertRed(final, 90, 50); self.assertRed(final, 90, 200)  # the camera, the panel


    def test_a_slide_from_another_moment(self):
        """A slide-only J-cut: from 0.4 to 0.6 s of the final the slide is read by an input of its own."""
        plan = [PLAN[0], dict(PLAN[1], j=[0.2, "slide"])]
        for n, (matrix, rng) in enumerate((("smpte170m", "tv"), ("bt470bg", "pc"))):
            with self.subTest(matrix=matrix, range=rng):
                rec = red(self.path(f"j{n}.mov"), matrix, rng)
                final = quiet(render.render_plan, plan, self.screen(), rec, self.path(f"jo{n}")).final
                self.assertRed(final, 90, 50, t=0.5); self.assertRed(final, 90, 200, t=0.5)

    def test_a_panel_of_the_canvas_colour_leaves_no_box(self):
        """The shipped vertical preset at its size, under a bt601 panel in the canvas's own colour with a white band:
        the panel's pixels equal the ground's, and white is 235."""
        P = preset.merge(preset.load(os.path.join(ROOT, "presets/tiktok-vertical.json")),
                         {"source": media.shipped_source("tiktok-vertical", 2518, 1726),
                          "camera_filter": {"mode": "off", "off": ""}})
        rec = media.recording(self.path("rec.mov"), d=0.4, video=f"color=c=gray:s=2518x1726:r=30:d=0.4,{SDR}")
        sl = P["layout"]["slide"]; x, y, w, h = (sl[k] for k in "xywh")
        self.assertEqual(P["canvas"]["bg"], "0x141B2D")  # 39, 137, 124 in bt601 and in bt709, by hand
        band = f"if(between(Y*{h}/H,{h // 2},{h * 3 // 4}),%s,%s)"
        panel = self.path("panel.mov")
        ff.run(["-y", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r=30:d=0.4", "-vf",
                f"format=yuv420p,geq=lum='{band % (235, 39)}':cb='{band % (128, 137)}':cr='{band % (128, 124)}',"
                "setparams=colorspace=smpte170m:range=tv", "-c:v", "libx264", "-crf", "0", panel])
        final = quiet(render.render_plan, [{"s": 0, "e": 0.2, "ev": []}], P, rec, self.path("o"), panel=panel,
                      crf="5").final
        ground = self.yuv(final, x // 4 * 2, y + h // 4, t=0.1)
        self.assertEqual(ground, (39, 137, 124))
        self.assertEqual(self.yuv(final, x + 4 + x % 2, y + h // 4, t=0.1), ground)
        self.assertEqual(self.yuv(final, x + w // 2, y + h // 2 + h // 8, t=0.1), (235, 128, 128))

    def test_clips_cached_before_the_conversion_are_redone(self):
        rec = red(self.path("rec.mov"), "smpte170m", "tv")
        with mock.patch.object(render, "VERSION", 5), mock.patch.object(color, "TAG", "null"), \
                mock.patch.object(color, "to_bt709", lambda c: "null"):  # as rendered before #171
            quiet(render.render_plan, PLAN, self.camera(), rec, self.path("o"))
        self.assertRed(quiet(render.render_plan, PLAN, self.camera(), rec, self.path("o")).final, 90, 60)

    def test_the_look_sheet_shows_the_finals_colours(self):
        """An untagged recording of a known colour: look.py's sheet shows that colour, not its bt601 reading."""
        rec = media.recording(self.path("rec.mov"), d=0.5, video="color=c=0xF5A623:s=320x240:r=30:d=0.5,format=gbrp,"
                              "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=unknown")
        self.assertEqual(ff.probe(rec).color.matrix, "")
        with Image.open(look.sheet(rec, self.camera(), [0.2], [("off", "")], self.path("looks.jpg"))) as im:
            got = im.convert("RGB").getpixel((160, 200))
        # blue: JPEG's own rounding, on the channel its chroma moves most. Read as bt601: about 254, 166, 30
        self.assertTrue(all(abs(g - w) <= tol for g, w, tol in zip(got, (0xF5, 0xA6, 0x23), (1, 1, 3))), got)


@media.skip_without_ffmpeg
class SdrPixelsUnchanged(Temp):
    """The joined final's decoded frames, with color.py's filters and with none ("null"), for a bt709 recording."""
    PLAN = [{"s": 0.1, "e": 0.6, "ev": [[0, 0.4, "Um {dois}"]]},
            {"s": 0.8, "e": 1.4, "ev": [[0, 0.5, "três"]], "j": [0.2, "slide"]},
            {"s": 1.5, "e": 1.9, "ev": [], "z": 1.1, "blur_rec": [[1.6, 1.8, 160, 0, 160, 120]]}]

    def both(self, P, rec, plan, new_opts={}, **opts):
        """Renders with the filters (its result is returned; new_opts are its alone) and without, and compares the
        finals frame by frame."""
        new = quiet(render.render_plan, plan, P, rec, self.path("new"), **opts, **new_opts)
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
        r = self.both(self.screen(), rec, self.PLAN, {"clean_video": self.path("clean.mp4")})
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
