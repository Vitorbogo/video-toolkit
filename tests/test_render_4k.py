"""render.py's 4K output: edit.json "resolution": "4k" (preset.output_scale) on the final render only, refused for a
recording under 4K, and a real 4K render whose captions and picture-in-picture sit at twice the 1080p positions.

    python3 -m unittest discover tests
"""
import contextlib, io, os, shutil, sys, tempfile, unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
from media import dump
from vtk import ff, preset, render, video

UHD = (3840, 2160)


class Scale(unittest.TestCase):
    """main() turns edit.json "resolution" into the final render's --scale; previews and explicit flags keep theirs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "clip"); os.mkdir(self.dir)
        dump([{"s": 0, "e": 1}], os.path.join(self.dir, "plan.json"))
        dump({"base": "presets/youtube-horizontal.json"}, os.path.join(self.dir, "preset.json"))
        p = mock.patch.object(video, "VIDEOS", self.tmp.name); p.start(); self.addCleanup(p.stop)

    def main(self, argv, size=UHD, resolution="4k", panel=(1920, 1080), level=None):
        edit = {} if resolution is None else {"resolution": resolution}
        if level is not None: edit["level"] = level
        dump(edit, os.path.join(self.dir, "edit.json"))
        calls = []
        def fake(plan, P, vid, out, **kw):
            calls.append(kw)
            return render.RenderResult(out=out, final=None, clips=1)
        probe = lambda path: ff.Probe(*(panel if path == "ill.mp4" else size), 1.0, 30.0)
        with mock.patch.object(render, "render_plan", fake), mock.patch.object(ff, "probe", probe), \
                contextlib.redirect_stdout(io.StringIO()):
            render.main(["--name", "clip", "--video", "rec.mov", *argv])
        return calls[0]["scale"]

    def test_the_final_render_doubles(self):
        self.assertEqual(self.main([]), 2.0)
        self.assertEqual(self.main(["--out", os.path.join(self.dir, "render")]), 2.0)

    def test_without_it_the_presets_canvas(self):
        self.assertEqual(self.main([], resolution=None), 1.0)

    def test_previews_another_out_and_an_explicit_scale_keep_theirs(self):
        self.assertEqual(self.main(["--preview"]), 0.5)  # the preview stays light
        self.assertEqual(self.main(["--out", "o"]), 1.0)
        self.assertEqual(self.main(["--scale", "1"]), 1.0)

    def test_a_recording_under_4k_is_refused_with_its_size(self):
        with self.assertRaises(SystemExit) as e:
            self.main([], size=(1920, 1080))
        self.assertIn("1920x1080", str(e.exception.code))
        self.assertIn("3840x2160", str(e.exception.code))

    def test_an_illustration_under_the_4k_slide_box_is_refused(self):
        # craft rule: upscaling the 1080p panel x2 adds pixels, not detail (as for a recording under 4K)
        with self.assertRaises(SystemExit) as e:
            self.main(["--panel", "ill.mp4"])
        msg = str(e.exception.code)
        self.assertIn("1920x1080", msg); self.assertIn("3840x2160", msg); self.assertIn("--panel", msg)

    def test_an_illustration_at_the_4k_slide_box_or_left_out_by_the_level_renders(self):
        self.assertEqual(self.main(["--panel", "ill.mp4"], panel=UHD), 2.0)
        self.assertEqual(self.main(["--panel", "ill.mp4"], level=1), 2.0)  # the level drops the panel
        self.assertEqual(self.main(["--panel", "ill.mp4", "--preview"]), 0.5)


def frame(path, size, t):
    """The RGB frame of path at t as an (h, w, 3) array."""
    return np.frombuffer(ff.grab(path, t, None, size), np.uint8).reshape(size[1], size[0], 3)


def caption_box(px, right):
    """(x0, y0, x1, y1) of the pixels that are not the blue screen, left of x = right (the camera box)."""
    r, g, b = (px[:, :right, i].astype(int) for i in range(3))
    ys, xs = np.nonzero(~((b > 180) & (r < 70) & (g < 70)))
    return xs.min(), ys.min(), xs.max(), ys.max()


@media.skip_without_ffmpeg
class Render4K(unittest.TestCase):
    """A 4K recording (a blue screen with a red camera window in its bottom-right corner) rendered by --name with
    "resolution": "4k" and, for reference, at the preset's 1080p: the 4K video is 3840x2160 with the camera box and
    the caption at twice the 1080p positions."""
    PLAN = [{"s": 0.2, "e": 0.6, "ev": [[0, 0.4, "Um dois"]]}]
    CAM = [960, 540, 2880, 1620]  # the red window in the recording

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        rec = media.recording(os.path.join(cls.d, "uhd.mov"), d=1,
                              video="color=c=blue:s=3840x2160:r=30:d=1,drawbox=x=2880:y=1620:w=960:h=540:color=red:t=fill")
        v = os.path.join(cls.d, "clip"); os.mkdir(v)
        dump({"base": "presets/youtube-horizontal.json", "canvas": {"fps": 30},
              "source": {"w": 3840, "h": 2160, "camera_crop": cls.CAM, "slide_crop": [1920, 1080, 0, 0]}},
             os.path.join(v, "preset.json"))
        dump(cls.PLAN, os.path.join(v, "plan.json"))
        dump({"resolution": "4k", "burn_captions": True}, os.path.join(v, "edit.json"))
        cls.P = preset.load(os.path.join(v, "preset.json"))
        with mock.patch.object(video, "VIDEOS", cls.d), contextlib.redirect_stdout(io.StringIO()):
            cls.final = render.main(["--name", "clip", "--video", rec]).final
            cls.hd = render.render_plan(cls.PLAN, cls.P, rec, os.path.join(cls.d, "hd"), burn=True).final
        cls.clean = os.path.join(v, "clean.mp4")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d)

    def test_3840x2160_at_the_recordings_rate_and_the_clean_picture_too(self):
        for path in (self.final, self.clean):
            pr = ff.probe(path)
            self.assertEqual((pr.w, pr.h, pr.fps), (3840, 2160, 30.0), path)
        self.assertEqual(len(ff.frames(self.final)), 12)

    def test_the_camera_box_scales_by_two(self):
        x, y, w, h = (2 * v for v in preset.camera_box(self.P))
        px = frame(self.final, UHD, 0.2)
        red = lambda cx, cy: px[cy, cx, 0] > 180 and px[cy, cx, 2] < 70
        for cx, cy in ((x + 16, y + 16), (x + w // 2, y + h // 2), (x + w - 16, y + h - 16)):
            self.assertTrue(red(cx, cy), (cx, cy, px[cy, cx]))
        for cx, cy in ((x - 12, y + 8), (x + 8, y - 12), (x + w + 12, y + h - 8), (x + w - 8, y + h + 12)):
            self.assertFalse(red(cx, cy), (cx, cy, px[cy, cx]))

    def test_the_caption_sits_at_twice_its_1080p_place(self):
        cam_x = preset.camera_box(self.P)[0]
        hd = caption_box(frame(self.hd, (1920, 1080), 0.2), cam_x - 8)
        uhd = caption_box(frame(self.final, UHD, 0.2), 2 * (cam_x - 8))
        self.assertLess(hd[1], hd[3])  # a caption is drawn
        for a, b in zip(hd, uhd):
            self.assertLessEqual(abs(2 * a - b), 6, (hd, uhd))


if __name__ == "__main__":
    unittest.main()
