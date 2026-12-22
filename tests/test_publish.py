"""publish.py: validates meta.json (types, limits, hashtags, cover, duration) and generates a deterministic publish.md.

    bin/test tests.test_publish
"""
import contextlib, copy, io, json, os, re, shutil, sys, tempfile, unicodedata, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import publish, srt, video

with open(os.path.join(ROOT, "presets", "publish.json"), encoding="utf-8") as f:
    P = json.load(f)
YT, TT = P["limits"]["youtube"], P["limits"]["tiktok"]

META = {
    "titles": ["Os 4 elementos de um bom prompt", "Alternativa curta"],
    "description": "Gancho curto.\n\nO que voce leva do video.",
    "tiktok_caption": "Gancho curto da legenda.",
    "hashtags": {"tiktok": ["#InteligenciaArtificial", "#Prompt", "#Produtividade"],
                 "youtube": ["#InteligenciaArtificial", "#Prompt", "#Produtividade"]},
    "hashtags_reason": "PROPOSTA: publico geral.",
    "cover": {"variant": "A", "reason": "Rosto aberto e texto legivel."},
}
THUMB = {"variants": [{"name": "A", "vertical": {"time_s": 14}}, {"name": "B"}]}
FILES = {"vertical": "cover%s_9x16_1080x1920.png", "youtube": "cover%s_16x9_1280x720.png"}  # thumb.py's names


def used_of(names, fmts=("vertical", "youtube")):
    """A covers/covers.json as thumb.py writes it, for those variants and formats."""
    return {n: {f: {"time_s": 14.0, "face_x": None, "file": FILES[f] % ("_" + n)} for f in fmts} for n in names}


def covers_of(used, nbytes=1000):
    """The covers/ listing publish.main builds ({file: png_info}) for the files in a covers.json."""
    return {e["file"]: ((1280, 720) if "16x9" in e["file"] else (1080, 1920), nbytes)
            for fs in used.values() for e in fs.values()}


USED = used_of("AB")
COVERS = covers_of(USED)


def meta(**over):
    M = copy.deepcopy(META)
    M.update(over)
    return M


def check(M, dur=45.0, thumb=THUMB, covers=COVERS, used=USED, **kw):
    return publish.validate(publish.nfc(M), P, dur, thumb, covers, used=used, **kw)


class Fields(unittest.TestCase):
    def assertError(self, M, snippet, **kw):
        errors, _ = check(M, **kw)
        self.assertTrue(any(snippet in e for e in errors), f"expected '{snippet}' in {errors}")

    def test_valid_meta(self):
        self.assertEqual(check(META), ([], []))

    def test_each_required_missing_or_empty(self):
        for k in publish.FIELDS:
            for empty in (None, "", [], {}):
                M = meta(); M[k] = empty
                with self.subTest(k=k, v=empty): self.assertError(M, f"missing or empty: {k}")
            M = meta(); del M[k]
            with self.subTest(k=k, v="del"): self.assertError(M, f"missing or empty: {k}")

    def test_wrong_types(self):
        cases = [
            (dict(titles="a single title"), "titles must"),
            (dict(titles=["a", "b", "c", "d"]), "titles must"),
            (dict(titles=["a", ""]), "titles must"),
            (dict(titles=["a", 3]), "titles must"),
            (dict(description=5), "description must be text"),
            (dict(description=0), "description must be text"),
            (dict(tiktok_caption=["x"]), "tiktok_caption must be text"),
            (dict(hashtags_reason={"a": 1}), "hashtags_reason must be text"),
            (dict(hashtags=["#a"]), "hashtags must be"),
            (dict(hashtags={"tiktok": ["#a", "#b", "#c"]}), "hashtags.youtube missing"),
            (dict(hashtags={"tiktok": [], "youtube": [], "instagram": []}), "unknown platform 'instagram'"),
            (dict(hashtags={"tiktok": "#a #b", "youtube": []}), "hashtags.tiktok must be a list"),
            (dict(hashtags={"tiktok": [], "youtube": [1]}), "hashtags.youtube must be a list"),
            (dict(cover="A"), "cover must be"),
            (dict(cover={"variant": "A"}), "cover.reason"),
            (dict(cover={"reason": "x", "variant": 1}), "cover.variant"),
            (dict(youtube_tags="ia, prompt"), "youtube_tags must"),
            (dict(pinned_comment=3), "pinned_comment must be text"),
            (dict(notes=["x"]), "notes must be text"),
            (dict(lang="pt-BR"), "lang must be"),
            (dict(lang="PT"), "lang must be"),
            (dict(lang=1), "lang must be"),
        ]
        for over, snippet in cases:
            with self.subTest(over=over): self.assertError(meta(**over), snippet)

    def test_meta_not_object(self):
        self.assertError(["x"], "JSON object")

    def test_empty_hashtags_are_valid(self):
        errors, _ = check(meta(hashtags={"tiktok": [], "youtube": []}))
        self.assertEqual(errors, [])

    def test_unknown_field_warns(self):
        errors, warnings = check(meta(pinned_coment="x"))
        self.assertEqual(errors, [])
        self.assertTrue(any("pinned_coment" in a for a in warnings))

    def test_lang_is_optional_and_accepted(self):
        for lang in ("pt", "en"):
            with self.subTest(lang=lang): self.assertEqual(check(meta(lang=lang)), ([], []))

    def test_lang_must_be_supported_and_match_the_spoken_language(self):
        errors, _ = check(meta(lang="fr"))
        self.assertTrue(any("'fr'" in e for e in errors), errors)
        errors, _ = publish.validate(publish.nfc(meta(lang="en")), P, 45.0, THUMB, COVERS, spoken="pt", used=USED)
        self.assertTrue(any("spoken in 'pt'" in e for e in errors), errors)
        self.assertEqual(publish.validate(publish.nfc(meta(lang="pt")), P, 45.0, THUMB, COVERS, spoken="pt", used=USED), ([], []))

    def test_old_portuguese_keys_fail_with_the_new_name(self):
        M = meta(); M["comentario_fixado"] = "x"
        errors, _ = check(M)
        self.assertEqual(errors, ["meta.json uses the old Portuguese key 'comentario_fixado': rename it to 'pinned_comment'"])


class Texts(unittest.TestCase):
    def test_title_over_max_is_error(self):
        errors, _ = check(meta(titles=["x" * (YT["title_max"] + 1)]))
        self.assertTrue(any("title 1" in e for e in errors))

    def test_title_only_over_visible_is_warning(self):
        errors, warnings = check(meta(titles=["x" * YT["title_max"]]))
        self.assertEqual(errors, [])
        self.assertTrue(any("title 1" in a and "feed" in a for a in warnings))
        errors, warnings = check(meta(titles=["x" * YT["title_visible_feed"]]))
        self.assertEqual((errors, warnings), ([], []))

    def test_nfc_before_counting(self):
        nfd = unicodedata.normalize("NFD", "é" * YT["title_max"])
        self.assertGreater(len(nfd), YT["title_max"])
        errors, _ = check(meta(titles=[nfd]))
        self.assertEqual(errors, [])

    def test_emoji_warns(self):
        errors, warnings = check(meta(tiktok_caption="Olha isso 🔥"))
        self.assertEqual(errors, [])
        self.assertTrue(any("emoji" in a and "tiktok_caption" in a for a in warnings))

    def test_hashtag_inside_text(self):
        for k, v in (("description", "Veja #IA aqui"), ("tiktok_caption", "#Prompt no comeco"), ("titles", ["Prompt #1 do ano"])):
            with self.subTest(k=k):
                errors, _ = check(meta(**{k: v}))
                self.assertTrue(any("hashtag in the text" in e for e in errors), errors)

    def test_hash_sign_that_is_not_a_hashtag(self):
        errors, _ = check(meta(description="Exemplo em C# e no site x.com/#secao; aspas &#39; ok"))
        self.assertEqual(errors, [])

    def test_less_greater_on_youtube(self):
        for k, v in (("titles", ["Prompt <bom>"]), ("description", "a > b")):
            with self.subTest(k=k):
                errors, _ = check(meta(**{k: v}))
                self.assertTrue(any("'<' or '>'" in e for e in errors), errors)
        errors, _ = check(meta(tiktok_caption="a > b"))
        self.assertEqual(errors, [])


class Hashtags(unittest.TestCase):
    def test_invalid(self):
        for h in ("IA", "#com espaco", "#a-b", "#", "#ponto."):
            with self.subTest(h=h):
                errors, _ = check(meta(hashtags={"tiktok": ["#Ok", h, "#Mais"], "youtube": []}))
                self.assertTrue(any("invalid hashtags in tiktok" in e for e in errors), errors)

    def test_accent_is_valid(self):
        errors, _ = check(meta(hashtags={"tiktok": ["#Inteligência", "#Prompt", "#Ação"], "youtube": []}))
        self.assertEqual(errors, [])

    def test_repeated_case_insensitive(self):
        errors, _ = check(meta(hashtags={"tiktok": [], "youtube": ["#IA", "#Prompt", "#ia"]}))
        self.assertTrue(any("repeated hashtags in youtube" in e and "#ia" in e for e in errors), errors)

    def test_outside_recommended_range_warns(self):
        errors, warnings = check(meta(hashtags={"tiktok": ["#A1"], "youtube": []}))
        self.assertEqual(errors, [])
        self.assertTrue(any(a.startswith("tiktok: 1 hashtags") for a in warnings))

    def test_youtube_60_ok_61_error(self):
        n = YT["hashtags_max"]
        errors, _ = check(meta(description="d", hashtags={"tiktok": [], "youtube": [f"#T{i}" for i in range(n)]}))
        self.assertEqual(errors, [])
        errors, _ = check(meta(description="d", hashtags={"tiktok": [], "youtube": [f"#T{i}" for i in range(n + 1)]}))
        self.assertTrue(any("hashtags on YouTube" in e for e in errors), errors)

    def test_caption_plus_hashtags_at_limit(self):
        hs = ["#Aa", "#Bb", "#Cc"]
        rest = TT["caption_max"] - len("\n\n" + " ".join(hs))
        errors, _ = check(meta(tiktok_caption="x" * rest, hashtags={"tiktok": hs, "youtube": []}))
        self.assertEqual(errors, [])
        errors, _ = check(meta(tiktok_caption="x" * (rest + 1), hashtags={"tiktok": hs, "youtube": []}))
        self.assertTrue(any("TikTok caption + hashtags" in e for e in errors), errors)

    def test_description_plus_hashtags_at_limit(self):
        hs = ["#Aa", "#Bb", "#Cc"]
        rest = YT["description_max"] - len("\n\n" + " ".join(hs))
        errors, _ = check(meta(description="x" * rest, hashtags={"tiktok": [], "youtube": hs}))
        self.assertEqual(errors, [])
        errors, _ = check(meta(description="x" * (rest + 1), hashtags={"tiktok": [], "youtube": hs}))
        self.assertTrue(any("description + hashtags" in e for e in errors), errors)

    def test_description_in_bytes_warns(self):
        errors, warnings = check(meta(description="ç" * 3000, hashtags={"tiktok": [], "youtube": []}))
        self.assertEqual(errors, [])
        self.assertTrue(any("bytes" in a for a in warnings))

    def test_youtube_tags_quotes_on_tag_with_space(self):
        self.assertEqual(publish.tags_total(["ia", "bom prompt"]), len("ia,bom prompt") + 2)
        full = ["x" * 99] * 5  # 5*99 + 4 commas = 499
        self.assertEqual(check(meta(youtube_tags=full))[0], [])
        with_space = full[:-1] + ["x" * 49 + " " + "x" * 49]  # 499 + 2 quotes = 501
        errors, _ = check(meta(youtube_tags=with_space))
        self.assertTrue(any("YouTube tags add up to 501" in e for e in errors), errors)


class NeverUse(unittest.TestCase):
    """meta.json "never_use_hashtags": the skill copies profile/channel.md's never-use list there; a match is an error."""
    def test_match_in_either_case_is_an_error(self):
        for listed, used in (("#usaria", "#UsarIA"), ("#UsarIA", "#usaria"), ("usaria", "#USARIA")):
            with self.subTest(listed=listed, used=used):
                M = meta(never_use_hashtags=[listed],
                         hashtags={"tiktok": ["#Prompt", used, "#Produtividade"], "youtube": []})
                errors, _ = check(M)
                self.assertTrue(any("never-use" in e and used in e and "tiktok" in e for e in errors), errors)

    def test_no_match_passes(self):
        self.assertEqual(check(meta(never_use_hashtags=["#usaria"])), ([], []))

    def test_no_list_no_check(self):
        errors, _ = check(meta(hashtags={"tiktok": ["#UsarIA", "#Prompt", "#Ia"], "youtube": []}))
        self.assertEqual(errors, [])

    def test_list_must_be_texts(self):
        for bad in ("#usaria", [1], [""]):
            with self.subTest(bad=bad):
                errors, _ = check(meta(never_use_hashtags=bad))
                self.assertTrue(any("never_use_hashtags must be a list" in e for e in errors), errors)


class CoverAndDuration(unittest.TestCase):
    def test_missing_variant(self):
        errors, _ = check(meta(cover={"variant": "Z", "reason": "x"}))
        self.assertTrue(any("cover variant 'Z'" in e for e in errors), errors)

    def test_a_variant_with_a_cover_layout_is_chosen_by_its_name(self):
        T = {"layout": "boxed", "variants": [{"name": "A", "vertical": {"time_s": 14}},
                                             {"name": "B", "layout": "reaction", "expression": "reaction"}]}
        M = meta(cover={"variant": "B", "reason": "Open face."})
        errors, _ = check(M, thumb=T)
        self.assertEqual(errors, [])
        md = publish.render("x", publish.nfc(M), P, 45.0, T, [], {"B": {"vertical": {"time_s": 2.5, "face_x": 0.5,
                                                                                      "file": FILES["vertical"] % "_B"}}})
        self.assertIn("**Recommended: variant B.**", md)
        self.assertIn("cover_B_9x16_1080x1920.png", md); self.assertIn("frame at ~2.5 s", md)

    def test_no_thumb_json(self):
        errors, _ = check(META, thumb=None)
        self.assertTrue(any("thumb.json" in e for e in errors), errors)

    def test_provisional_cover(self):
        for reason in ("PROVISIONAL: pick after thumb.py", "PROVISÓRIA: escolher depois do thumb.py"):
            with self.subTest(reason=reason):
                errors, _ = check(meta(cover={"variant": "A", "reason": reason}))
                self.assertTrue(any("provisional" in e for e in errors), errors)

    def test_no_covers_folder(self):
        errors, _ = check(META, covers=None)
        self.assertTrue(any("covers folder" in e for e in errors), errors)

    def test_cover_file_missing(self):
        errors, _ = check(META, covers={FILES["vertical"] % "_A": ((1080, 1920), 1000)})
        self.assertTrue(any("cover_A_16x9" in e for e in errors), errors)

    def test_covers_come_from_covers_json(self):
        errors, _ = check(META, used=None)
        self.assertTrue(any("covers.json lists no cover of variant 'A'" in e for e in errors), errors)
        old = {"A": {"vertical": {"time_s": 1.0, "face_x": None}}}  # written before thumb.py named the files
        errors, _ = check(META, used=old)
        self.assertTrue(any("run thumb.py" in e for e in errors), errors)

    def test_a_short_needs_its_9x16(self):
        errors, _ = check(META, used=used_of("AB", ("youtube",)))
        self.assertTrue(any("lists no 9:16 cover of variant 'A'" in e for e in errors), errors)

    def test_16x9_over_youtubes_thumbnail_limits_is_an_error(self):
        T = YT["thumbnail"]
        for info, msg in ((((1280, 720), T["max_bytes"] + 1), "over YouTube's thumbnail limit"),
                          (((1920, 1080), 1000), "YouTube's thumbnail is 1280x720"),
                          ((None, 1000), "is not a PNG")):
            with self.subTest(msg=msg):
                errors, _ = check(META, covers={**COVERS, FILES["youtube"] % "_A": info})
                self.assertTrue(any("cover_A_16x9" in e and msg in e for e in errors), errors)
        self.assertEqual(check(META, covers={**COVERS, FILES["youtube"] % "_A": ((1280, 720), T["max_bytes"])}), ([], []))

    def test_zero_duration_is_error(self):
        errors, _ = check(META, dur=0.0)
        self.assertTrue(any("0.0 s" in e for e in errors), errors)

    def test_duration_over_short_warns_with_one_decimal(self):
        errors, warnings = check(META, dur=230.0)
        self.assertEqual(errors, [])
        self.assertTrue(any("230.0 s" in a for a in warnings), warnings)
        self.assertEqual(check(META, dur=230.0, kind="short"), (errors, warnings))

    def test_a_long_video_has_no_short_duration_warning(self):
        # kind "long" (a horizontal video): the 180 s limit is the Shorts one, it never applied
        errors, warnings = check(META, dur=600.0, kind="long")
        self.assertEqual(errors, [])
        self.assertFalse(any("Short" in a for a in warnings), warnings)


LONG_THUMB = {"variants": [{"name": n} for n in ("v1", "v2", "v3")]}
LONG_USED = used_of(["v1", "v2", "v3"], ("youtube",))  # a long video: thumb.py makes only the 16:9


class LongCover(unittest.TestCase):
    """A long video: the 16:9 is the primary cover, no 9:16 needed, and cover.compare for YouTube's Test & Compare."""
    def check(self, cover, kind="long", covers=None):
        return check(dict(long_meta() if kind == "long" else meta(), cover=cover), thumb=LONG_THUMB, used=LONG_USED, covers=covers or covers_of(LONG_USED),
                     kind=kind)

    def md(self, cover):
        return publish.render("x", publish.nfc(dict(long_meta(), cover=cover)), P, 600.0, LONG_THUMB, [], LONG_USED,
                              kind="long")

    def test_one_16x9_needs_no_9x16_and_is_the_upload(self):
        cover = {"variant": "v2", "reason": "Open face."}
        self.assertEqual(self.check(cover), ([], []))
        md = self.md(cover)
        self.assertIn("- Files: `cover_v2_16x9_1280x720.png` (YouTube)\n", md)
        self.assertIn("Thumbnail > Upload file: `cover_v2_16x9_1280x720.png`", md)
        self.assertNotIn("TikTok: in the cover editor", md)

    def test_the_16x9_comes_first_when_the_9x16_was_asked_for(self):
        used = used_of(["v1"])
        md = publish.render("x", publish.nfc(meta(cover={"variant": "v1", "reason": "r"})), P, 600.0, LONG_THUMB, [],
                            used, kind="long")
        self.assertIn("`cover_v1_16x9_1280x720.png` (YouTube) and `cover_v1_9x16_1080x1920.png` (vertical)", md)
        self.assertIn("- TikTok: in the cover editor, pick the frame at ~14 s (the frame used in variant v1).", md)

    def test_a_long_video_needs_its_16x9(self):
        used = used_of(["v2"], ("vertical",))
        errors, _ = check(meta(cover={"variant": "v2", "reason": "r"}), thumb=LONG_THUMB, used=used,
                          covers=covers_of(used), kind="long")
        self.assertTrue(any("lists no 16:9 cover of variant 'v2'" in e for e in errors), errors)

    def test_compare_lists_the_variants_with_the_test_and_compare_steps(self):
        cover = {"variant": "v2", "reason": "r", "compare": ["v1", "v2", "v3"]}
        self.assertEqual(self.check(cover), ([], []))
        md = self.md(cover)
        self.assertIn("Test & Compare (3 thumbnails)", md)
        self.assertIn("upload `cover_v2_16x9_1280x720.png`, `cover_v1_16x9_1280x720.png`, "
                      "`cover_v3_16x9_1280x720.png`", md)  # the recommended one first

    def test_bad_compare_sets_are_errors(self):
        for cmp, msg in ((["v2"], "2 to 3"), (["v1", "v3"], "among them"), (["v2", "v2"], "different"),
                         (["v1", "v2", "v3", "v4"], "up to 3"), ("v1", "list of thumb.json variant names"),
                         (["v2", "zz"], "variant 'zz' does not exist")):
            with self.subTest(cmp=cmp):
                errors, _ = self.check({"variant": "v2", "reason": "r", "compare": cmp})
                self.assertTrue(any(msg in e for e in errors), errors)

    def test_compare_is_refused_on_a_short(self):
        errors, _ = self.check({"variant": "v2", "reason": "r", "compare": ["v1", "v2"]}, kind="short")
        self.assertTrue(any("does not take Shorts" in e for e in errors), errors)

    def test_every_compared_16x9_is_checked_against_the_limits(self):
        covers = {**covers_of(LONG_USED), "cover_v3_16x9_1280x720.png": ((1280, 720), YT["thumbnail"]["max_bytes"] + 1)}
        errors, _ = self.check({"variant": "v2", "reason": "r", "compare": ["v2", "v3"]}, covers=covers)
        self.assertTrue(any("cover_v3_16x9" in e and "over YouTube's thumbnail limit" in e for e in errors), errors)
        self.assertEqual(self.check({"variant": "v2", "reason": "r"}, covers=covers), ([], []))


def fake_ffprobe(bindir, duration):
    """An ffprobe that reports a 1080x1920 30 fps video of `duration` (a string, as ffprobe prints it)."""
    p = os.path.join(bindir, "ffprobe")
    out = json.dumps({"streams": [{"width": 1080, "height": 1920, "r_frame_rate": "30/1"}],
                      "format": {"duration": duration}})
    with open(p, "w") as f:
        f.write(f"#!/bin/sh\necho '{out}'\n")
    os.chmod(p, 0o755)


class Duration(unittest.TestCase):
    def test_missing_video(self):
        with self.assertRaisesRegex(ValueError, "video not found"):
            publish.duration("/does/not/exist.mp4")

    def test_no_ffprobe(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "f.mp4"); open(v, "w").close()
            with mock.patch.dict(os.environ, {"PATH": d}):
                with self.assertRaisesRegex(ValueError, "ffprobe not found"):
                    publish.duration(v)

    def test_rounds_and_unreadable_output(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "f.mp4"); open(v, "w").close()
            fake_ffprobe(d, "45.47")
            with mock.patch.dict(os.environ, {"PATH": d}):
                self.assertEqual(publish.duration(v), 45.5)
            fake_ffprobe(d, "N/A")
            with mock.patch.dict(os.environ, {"PATH": d}):
                with self.assertRaisesRegex(ValueError, "could not read the duration"):
                    publish.duration(v)


class Main(unittest.TestCase):
    """End to end: video folder in a temp dir (absolute --name), ff.probe reading final.mp4 as a video of
    self.duration s (ffprobe's own output: Duration), and an empty PATH."""
    @classmethod
    def setUpClass(cls):
        cls.covers = tempfile.mkdtemp()  # encoded once, copied into each test's folder
        cls.addClassCleanup(shutil.rmtree, cls.covers)
        from PIL import Image
        for f, (size, _) in COVERS.items(): Image.new("RGB", size).save(os.path.join(cls.covers, f))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.bin = os.path.join(d, "bin"); os.mkdir(self.bin)
        self.duration = 62.34
        self.vdir = os.path.join(d, "my-video")
        shutil.copytree(self.covers, os.path.join(self.vdir, "covers"))
        self.write(os.path.join("covers", "covers.json"), USED)
        self.video = os.path.join(self.vdir, "final.mp4"); open(self.video, "w").close()
        self.write("meta.json", META); self.write("thumb.json", THUMB)
        self.out = os.path.join(self.vdir, "publish.md")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        with open(os.path.join(self.vdir, name), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))

    @contextlib.contextmanager
    def offline(self):
        probe = lambda v: publish.ff.Probe(1080, 1920, self.duration, 30.0)
        with mock.patch.dict(os.environ, {"PATH": self.bin}), mock.patch.object(publish.ff, "probe", probe):
            yield

    def run_main(self, *extra, video=None):
        buf = io.StringIO()
        with self.offline(), contextlib.redirect_stdout(buf):
            rc = publish.main(["--name", self.vdir, "--video", video or self.video, *extra])
        return rc, buf.getvalue()

    def read(self):
        with open(self.out, "rb") as f: return f.read()

    def test_deterministic_without_date(self):
        rc, _ = self.run_main()
        self.assertEqual(rc, 0)
        a = self.read()
        rc, _ = self.run_main()
        self.assertEqual(a, self.read())
        txt = a.decode("utf-8")
        self.assertNotRegex(txt, r"\d{4}-\d{2}-\d{2}")
        self.assertIn("# Publish — my-video", txt)
        self.assertIn("duration 1:02", txt)
        self.assertNotIn("language", txt)  # no lang in meta.json: nothing shown
        self.assertIn("cover_A_9x16_1080x1920.png", txt)
        self.assertIn("~14 s", txt)
        self.assertIn(f"the first {YT['hashtags_above_title']} hashtags", txt)

    def test_the_short_warning_follows_the_video_preset_kind(self):
        # no preset.json: the vertical base, a short, warned past 180 s; a horizontal preset (kind long) is not
        self.duration = 600.0
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("does not treat it as a Short", out)
        self.write("preset.json", {"base": "presets/youtube-horizontal.json"})
        self.write("meta.json", dict(long_meta(), cover=META["cover"]))  # no TikTok fields: they would warn
        self.write("captions.pt.srt", self.SRT)  # a long video's subtitles (test_a_long_video_needs_the_spoken_languages_srt)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertNotIn("Short", out)
        self.assertIn("(1 warning(s))", out)
        self.assertIn("no \"chapters\" in edit.json", out)  # the only one: a long video's (#113)

    def test_an_unreadable_preset_is_an_error_not_a_traceback(self):
        for bad in ({"base": "presets/no-such-base.json"}, {"kind": "medium"}):
            self.write("preset.json", bad)
            rc, out = self.run_main()
            self.assertEqual(rc, 1)
            self.assertIn("ERROR: video preset unreadable", out)
            self.assertFalse(os.path.exists(self.out))

    def test_hashtags_shown_as_the_platform_reads_them(self):
        self.write("meta.json", meta(hashtags={"tiktok": ["#UsarIA", "#Prompt", "#Ação"], "youtube": ["#ClaudeCode"]}))
        self.assertEqual(self.run_main()[0], 0)
        txt = self.read().decode("utf-8")
        self.assertIn("- TikTok: `#usaria` `#prompt` `#ação`", txt)
        self.assertIn("- YouTube: `#claudecode`", txt)
        self.assertIn("#UsarIA", txt)  # the caption keeps the CamelCase as written

    def test_no_hashtags_no_lowercase_line(self):
        self.write("meta.json", meta(hashtags={"tiktok": [], "youtube": []}))
        self.assertEqual(self.run_main()[0], 0)
        self.assertNotIn("- TikTok: `", self.read().decode("utf-8"))

    PT_WORDS = [{"w": w, "start": 0, "end": 0} for w in "Hoje eu quero mostrar para vocês como isso é feito.".split()]

    def test_spoken_language_detected_when_transcript_has_no_lang(self):
        # transcripts written before English support have no "lang" key (or null): detect, like cuts.py
        self.write("meta.json", meta(lang="en"))
        for t in ({"words": self.PT_WORDS}, {"words": self.PT_WORDS, "lang": None}):
            with self.subTest(transcript=t):
                self.write("transcript.json", t)
                rc, out = self.run_main()
                self.assertEqual(rc, 1)
                self.assertIn("spoken in 'pt'", out)

    def test_language_not_checked_warns(self):
        self.write("meta.json", meta(lang="en"))
        self.write("transcript.json", {"words": [{"w": "Ok.", "start": 0, "end": 0}]})
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("WARNING: language not checked", out)
        self.assertIn("edit.json", out)

    def test_language_not_checked_names_a_missing_transcript(self):
        self.write("meta.json", meta(lang="en"))
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("WARNING: language not checked", out)
        self.assertIn("no transcript.json", out)

    def test_unsupported_spoken_language_is_an_error(self):
        # an unsupported code is not "can't tell": cuts.py refuses it, so publish does too
        self.write("meta.json", meta(lang="en"))
        self.write("edit.json", {"lang": "es"})
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: language 'es' (from edit.json) is not supported", out)

    def test_lang_shown_and_content_kept_as_written(self):
        self.write("meta.json", meta(lang="en", titles=["The 4 parts of a good prompt"]))
        self.assertEqual(self.run_main()[0], 0)
        txt = self.read().decode("utf-8")
        self.assertIn("language en", txt)
        self.assertIn("The 4 parts of a good prompt", txt)

    SRT = "1\n00:00:00,100 --> 00:00:01,950\nOi, tudo bem?\n\n"

    def long(self):
        self.write("preset.json", {"base": "presets/youtube-horizontal.json"})
        self.write("edit.json", {"lang": "pt"})

    def test_the_srt_is_listed_to_upload(self):
        self.write("captions.pt.srt", self.SRT)
        self.assertEqual(self.run_main()[0], 0)
        txt = self.read().decode("utf-8")
        self.assertIn("## Subtitles", txt)
        self.assertIn("- `captions.pt.srt`: upload it as the video's subtitles", txt)

    def test_no_srt_no_section_for_a_short(self):
        self.assertEqual(self.run_main()[0], 0)
        self.assertNotIn("## Subtitles", self.read().decode("utf-8"))

    def test_a_long_video_needs_the_spoken_languages_srt(self):
        self.long()
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: a long video's subtitles are missing: captions.pt.srt", out)
        self.write("captions.en.srt", self.SRT)  # another language's is not it
        self.assertEqual(self.run_main()[0], 1)
        self.write("captions.pt.srt", self.SRT)
        self.assertEqual(self.run_main()[0], 0)

    def test_no_srt_needed_below_the_captions_level(self):
        self.long()
        self.write("edit.json", {"lang": "pt", "level": 1})
        self.assertEqual(self.run_main()[0], 0)

    def test_an_srt_older_than_the_plan_is_refused(self):
        self.write("captions.pt.srt", self.SRT)
        self.write("plan.json", [])
        os.utime(os.path.join(self.vdir, "captions.pt.srt"), (1, 1))
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: captions.pt.srt is older than plan.json", out)

    def test_below_the_captions_level_a_leftover_srt_is_not_checked_or_listed(self):
        self.write("edit.json", {"level": 1})
        self.write("captions.pt.srt", self.SRT)
        self.write("plan.json", [])
        os.utime(os.path.join(self.vdir, "captions.pt.srt"), (1, 1))
        self.assertEqual(self.run_main()[0], 0)
        self.assertNotIn("## Subtitles", self.read().decode("utf-8"))

    def test_the_file_name_pattern_is_srt_py_s(self):
        self.assertEqual(publish.RX_SRT.match(srt.FILE.format(lang="pt")).group(1), "pt")
        self.assertIsNone(publish.RX_SRT.match("captions.pt.srt.stale"))

    def run_name_only(self, name):
        buf = io.StringIO()
        with self.offline(), contextlib.redirect_stdout(buf):
            rc = publish.main(["--name", name])
        return rc, buf.getvalue()

    def test_name_alone_uses_the_folders_final_video(self):
        self.assertEqual(self.run_name_only(self.vdir)[0], 0)
        os.remove(self.video)
        rc, out = self.run_name_only(self.vdir)
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: video not found: " + self.video, out)

    def test_plain_name_is_a_folder_under_videos(self):
        with mock.patch.object(video, "VIDEOS", os.path.dirname(self.vdir)):
            self.assertEqual(self.run_name_only("my-video")[0], 0)
        self.assertTrue(os.path.exists(self.out))

    def test_bad_name_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            publish.main(["--name", "../x"])
        self.assertIn("--name must be a plain folder name", err.getvalue())

    def test_below_the_cover_level_publish_needs_no_cover(self):
        # level 2 makes no cover (src/vtk/levels.py): no covers/, no thumb.json, no "cover" in meta.json
        shutil.rmtree(os.path.join(self.vdir, "covers")); os.remove(os.path.join(self.vdir, "thumb.json"))
        self.write("meta.json", {k: v for k, v in META.items() if k != "cover"})
        self.write("edit.json", {"level": 2})
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertIn("cover: skipped: level 2 (basic); from level 3 (full)", out)
        self.assert_no_cover()
        self.write("meta.json", META)  # a "cover" left in meta.json is ignored, and said so
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertIn("WARNING: \"cover\" in meta.json ignored", out)
        self.assert_no_cover()

    def test_the_burned_captions_check_follows_burn_captions(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertIn(BURNED_CHECK, self.read().decode("utf-8"))  # a short's captions are burned by default
        self.write("edit.json", {"burn_captions": False})
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn(BURNED_CHECK, self.read().decode("utf-8"))
        self.write("edit.json", {"level": 1})  # no captions at all
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn(BURNED_CHECK, self.read().decode("utf-8"))
        self.write("edit.json", {"burn_captions": "yes"})
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn('ERROR: "burn_captions" in edit.json must be true or false', out)

    def test_below_the_cover_level_a_leftover_covers_json_is_not_read(self):
        self.write("edit.json", {"level": 2})
        self.write(os.path.join("covers", "covers.json"), "{ not json")
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("covers.json", out)

    def assert_no_cover(self):
        txt = self.read().decode("utf-8")
        for x in ("## Cover", "cover_", "variant", "Cover chosen"): self.assertNotIn(x, txt)

    def test_from_the_cover_level_the_cover_is_required(self):
        self.write("edit.json", {"level": 3})
        shutil.rmtree(os.path.join(self.vdir, "covers"))
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: covers folder not found", out)

    def test_an_invalid_level_is_an_error(self):
        self.write("edit.json", {"level": 9})
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("1 (cuts), 2 (basic), 3 (full), 4 (animated), not 9", out)

    def test_missing_video_without_traceback(self):
        rc, out = self.run_main(video=os.path.join(self.vdir, "no.mp4"))
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: video not found", out)

    def test_broken_meta_json(self):
        self.write("meta.json", "{ not json")
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: meta.json unreadable", out)

    def test_missing_meta_json_lists_fields(self):
        os.remove(os.path.join(self.vdir, "meta.json"))
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("hashtags_reason", out)

    def test_covers_in_another_folder(self):
        rc, out = self.run_main("--covers", os.path.join(self.vdir, "does-not-exist"))
        self.assertEqual(rc, 1)
        self.assertIn("covers folder", out)

    def test_error_does_not_leave_old_publish_md(self):
        self.assertEqual(self.run_main()[0], 0)
        old = self.read()
        self.write("meta.json", meta(cover={"variant": "Z", "reason": "x"}))
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(self.out))
        self.assertIn("stale", out)
        with open(self.out + ".stale", "rb") as f: self.assertEqual(f.read(), old)
        self.write("meta.json", META)
        self.assertEqual(self.run_main()[0], 0)
        self.assertFalse(os.path.exists(self.out + ".stale"))

    def test_a_long_video_reads_its_kind_from_preset_json(self):
        self.write("preset.json", {"base": "presets/camera-horizontal.json"})
        self.write("thumb.json", LONG_THUMB); self.write(os.path.join("covers", "covers.json"), LONG_USED)
        from PIL import Image
        for f in covers_of(LONG_USED): Image.new("RGB", (1280, 720)).save(os.path.join(self.vdir, "covers", f))
        self.write("meta.json", meta(cover={"variant": "v1", "reason": "r", "compare": ["v1", "v2", "v3"]}))
        self.write("captions.pt.srt", self.SRT)  # a long video's subtitles
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertIn("Test & Compare (3 thumbnails)", self.read().decode("utf-8"))

    def test_error_without_publish_md_creates_nothing(self):
        self.write("meta.json", meta(titles="x"))
        rc, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(f for f in os.listdir(self.vdir) if f.startswith("publish")), [])


class PinnedComment(unittest.TestCase):
    """pinned_comment ends with a yes/no question: anything else warns."""
    def test_without_question_mark_warns(self):
        errors, warnings = check(meta(pinned_comment="Part 2 is up."))
        self.assertEqual(errors, [])
        self.assertTrue(any("pinned_comment" in w and "?" in w for w in warnings), warnings)

    def test_question_passes(self):
        self.assertEqual(check(meta(pinned_comment="Did part 1 work for you?  ")), ([], []))


SERIES = {"name": "Prompts from scratch", "part": 2, "of": 3, "previous": "prompts-part-1"}


class Series(unittest.TestCase):
    """meta.json "series": several parts of one topic, published as a series."""
    def test_valid_series(self):
        for s in (SERIES, {"name": "X", "part": 1, "of": 1}, {**SERIES, "part": 3, "days": [2, 3]}):
            with self.subTest(s=s): self.assertEqual(check(meta(series=s)), ([], []))

    def test_invalid_part_numbers(self):
        for part, of in ((0, 3), (4, 3), (-1, 3), (1, 0), (1.5, 3), ("2", 3), (True, 3), (2, "3")):
            with self.subTest(part=part, of=of):
                errors, _ = check(meta(series={**SERIES, "part": part, "of": of}))
                self.assertTrue(any(e.startswith("series") for e in errors), errors)

    def test_invalid_fields(self):
        for s in ("Prompts", {**SERIES, "name": " "}, {k: v for k, v in SERIES.items() if k != "name"},
                  {**SERIES, "previous": ""}, {**SERIES, "days": [2, 1]}, {**SERIES, "days": [0, 1]}, {**SERIES, "days": 2}):
            with self.subTest(s=s):
                errors, _ = check(meta(series=s))
                self.assertTrue(any(e.startswith("series") for e in errors), errors)

    def test_later_part_without_previous_warns(self):
        errors, warnings = check(meta(series={"name": "X", "part": 2, "of": 3}))
        self.assertEqual(errors, [])
        self.assertTrue(any("series" in w and "previous" in w for w in warnings), warnings)


def series_section(series, kind="short"):
    """publish.md's "## Series" section ("" when there is none)."""
    M = publish.nfc(meta(**({"series": series} if series else {})))
    md = publish.render("v", M, P, 45.0, THUMB, [], kind=kind)
    return md.split("## Series\n", 1)[1].split("\n## ", 1)[0] if "## Series\n" in md else ""


class SeriesSection(unittest.TestCase):
    def test_no_series_no_section(self):
        self.assertEqual(series_section(None), "")

    def test_middle_part(self):
        s = series_section(SERIES)
        self.assertIn("Prompts from scratch", s)
        self.assertIn("part 2 of 3", s)
        self.assertIn("1 to 2 days after part 1 is up", s)
        self.assertIn("Related video", s)
        self.assertIn("`prompts-part-1`", s)
        self.assertIn("playlist", s)
        self.assertIn("part 3", s)

    def test_related_video_step_follows_youtube_help(self):
        # https://support.google.com/youtube/answer/14075157
        s = series_section(SERIES)
        self.assertIn("YouTube Studio > Content > open this Short > Related video: pick `prompts-part-1` > Save", s)
        self.assertIn("needs advanced features", s)
        self.assertIn("part 1 must be public or unlisted", s)

    def test_a_long_video_has_no_related_video_step(self):
        s = series_section(SERIES, "long")  # Related video links a Short to another video: a long one has none
        self.assertNotIn("Related video", s)
        self.assertIn("1 to 2 days after part 1 is up", s)
        self.assertIn("playlist", s)
        self.assertIn("part 3", s)

    def test_first_part_has_no_related_video_and_points_to_part_2(self):
        s = series_section({"name": "X", "part": 1, "of": 2})
        self.assertNotIn("Related video", s)
        self.assertIn("part 2", s)

    def test_last_part_has_no_next(self):
        s = series_section({**SERIES, "part": 3, "previous": "prompts-part-2", "days": [3, 3]})
        self.assertIn("3 days after part 2 is up", s)
        self.assertIn("last part", s)

    def test_dates_are_relative(self):
        self.assertIsNone(re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}", series_section(SERIES)))


GOLDEN_SHORT = os.path.join(ROOT, "tests", "fixtures", "publish-short.md")  # written by main before #113


class ShortUnchanged(unittest.TestCase):
    """The short flow's publish.md stays byte for byte what main wrote before the long videos' chapters (#113)."""
    M = publish.nfc(meta(lang="pt", youtube_tags=["prompt", "ia generativa"], pinned_comment="Ja usa isso no trabalho?",
                         notes="Postar de manha.", series={"name": "Prompts", "part": 2, "of": 3, "previous": "prompts-1"}))

    def test_render_matches_the_golden_file(self):
        errors, warnings = publish.validate(self.M, P, 45.0, THUMB, COVERS, used=USED)
        self.assertEqual(errors, [])
        with open(GOLDEN_SHORT, encoding="utf-8", newline="") as f:
            self.assertEqual(publish.render("my-video", self.M, P, 45.0, THUMB, warnings, USED), f.read())


# final time: piece 1 0-4, piece 2 4-26, piece 3 26-53, piece 4 53-71 (tests/test_chapters.py Stamps)
LONG_PLAN = [{"s": s, "e": e, "ev": []} for s, e in ((1.0, 5.0), (8.0, 30.0), (33.0, 60.0), (62.0, 80.0))]
LONG_CHAPTERS = [{"at": 0, "title": "Intro"}, {"at": 20.0, "title": "Setup"}, {"at": 31.0, "title": "Demo"},
                 {"at": 70.0, "title": "Wrap-up"}]
STAMPS = ["0:00 Intro", "0:16 Setup", "0:26 Demo", "1:01 Wrap-up"]


class ChapterStamps(unittest.TestCase):
    def stamps(self, chs=LONG_CHAPTERS, plan=LONG_PLAN, dur=71.0):
        return publish.chapter_stamps({"chapters": chs} if chs is not None else {}, plan, 30.0, dur,
                                      limits=YT["chapters"])

    def test_each_at_its_start_in_the_rendered_video(self):
        self.assertEqual(self.stamps(), (STAMPS, [], []))

    def test_refused_chapters_never_reach_the_description(self):
        stamps, errors, warnings = self.stamps(LONG_CHAPTERS[:2])
        self.assertEqual((stamps, errors), ([], []))
        self.assertIn("chapters refused", warnings[0])
        self.assertIn("at least 3", warnings[0])

    def test_the_rules_are_the_ones_given(self):
        stamps, errors, warnings = publish.chapter_stamps({"chapters": LONG_CHAPTERS}, LONG_PLAN, 30.0, 71.0,
                                                          limits=dict(YT["chapters"], min_count=5))
        self.assertEqual((stamps, errors), ([], []))
        self.assertIn("at least 5", warnings[0])
        stamps, errors, _ = publish.chapter_stamps({"chapters": LONG_CHAPTERS}, LONG_PLAN, 30.0, 71.0, limits=None)
        self.assertEqual(stamps, [])
        self.assertTrue(any("limits.youtube.chapters" in e for e in errors), errors)

    def test_no_chapters_warns(self):
        self.assertEqual(self.stamps(None)[:2], ([], []))
        self.assertIn("no \"chapters\"", self.stamps(None)[2][0])

    def test_errors(self):
        for kw, snippet in ((dict(plan=None), "plan.json is missing"),
                            (dict(dur=80.0), "rendered from another plan"),
                            (dict(chs=[{"at": 0}]), "\"title\"")):
            stamps, errors, _ = self.stamps(**kw)
            self.assertEqual(stamps, [], kw)
            self.assertTrue(any(snippet in e for e in errors), (kw, errors))
        plan = LONG_PLAN[:3] + [dict(LONG_PLAN[3], e=79.967)]  # 70.967 s: within a frame of 71.0 (read to 0.1 s)
        self.assertEqual(self.stamps(plan=plan)[1], [])

    def test_in_the_description_between_the_text_and_the_hashtags(self):
        M = meta()
        d = publish.youtube_description(M, STAMPS)
        self.assertEqual(d, M["description"] + "\n\n" + "\n".join(STAMPS) + "\n\n" + " ".join(M["hashtags"]["youtube"]))
        self.assertEqual(publish.youtube_description(M), publish.youtube_description(M, []))

    def test_validated_with_the_description(self):
        kw = dict(cover=False, kind="long")
        M = long_meta()
        self.assertEqual(check(M, stamps=STAMPS, **kw), ([], []))
        long_text = "x" * (YT["description_max"] - 80)
        self.assertEqual(check(dict(M, description=long_text), **kw)[0], [])  # fits without the chapters
        errors, _ = check(dict(M, description=long_text), stamps=STAMPS, **kw)
        self.assertTrue(any("description + hashtags" in e for e in errors), errors)
        errors, _ = check(M, stamps=["0:00 <Intro>"], **kw)
        self.assertTrue(any("chapters has '<' or '>'" in e for e in errors), errors)

    def test_a_timestamp_written_in_the_description_is_refused_on_a_long_video(self):
        M = meta(description="Hook.\n\n0:00 Intro\n1:10 Demo"); del M["cover"]
        errors, _ = check(M, cover=False, kind="long")
        self.assertTrue(any("timestamp line" in e for e in errors), errors)
        M = meta(description="Hook.\n\n16:00 Outro"); del M["cover"]
        errors, _ = check(M, cover=False, kind="long")
        self.assertTrue(any("('16:00'...)" in e for e in errors), errors)  # the line quoted, not the newline before it
        self.assertEqual(check(meta(description="Hook.\n\n0:00 Intro"))[0], [])  # a short: as before


BURNED_CHECK = "Burned-in captions checked on a phone"  # presets/publish.json's checklist item


def long_meta(**over):
    """A long video's meta.json: no TikTok caption, no TikTok hashtags, no cover (below the cover's level)."""
    M = meta(**over)
    for k in ("tiktok_caption", "cover"): M.pop(k, None)
    M["hashtags"] = {"youtube": M["hashtags"]["youtube"]}
    return M


class NoTikTokOnALongVideo(unittest.TestCase):
    """A long video is not posted to TikTok: no caption or TikTok hashtags needed, no TikTok section or check."""
    def test_a_long_video_needs_no_tiktok_fields(self):
        self.assertEqual(check(long_meta(), cover=False, kind="long"), ([], []))
        errors, _ = check(long_meta(), cover=False)  # a short still needs them
        self.assertTrue(any("missing or empty: tiktok_caption" in e for e in errors), errors)
        self.assertTrue(any("hashtags.tiktok missing" in e for e in errors), errors)

    def test_tiktok_fields_left_on_a_long_video_are_ignored_and_said(self):
        M = meta(tiktok_caption="#bad caption <x>"); del M["cover"]
        errors, warnings = check(M, cover=False, kind="long")
        self.assertEqual(errors, [])
        self.assertIn("tiktok_caption, hashtags.tiktok in meta.json ignored: a long video is not posted to TikTok",
                      warnings[0])
        M["hashtags"]["tiktok"] = []
        _, warnings = check(dict(M, tiktok_caption=""), cover=False, kind="long")
        self.assertEqual(warnings, [])

    def test_a_long_videos_publish_md_has_no_tiktok(self):
        md = publish.render("x", publish.nfc(long_meta()), P, 600.0, None, [], level=2, kind="long", burned=False)
        self.assertNotIn("TikTok", md)
        self.assertIn("## YouTube", md)
        self.assertIn("- YouTube: `#inteligenciaartificial`", md)
        md = publish.render("x", publish.nfc(meta()), P, 600.0, None, [], level=2, kind="long", burned=True)
        self.assertNotIn("TikTok", md)  # fields left in meta.json, captions burned on request: still none

    def test_the_burned_captions_check_is_a_shorts_with_burned_captions(self):
        for kind, level, burned, listed in (("short", 4, True, True), ("short", 4, False, False),
                                            ("short", 1, True, False), ("long", 4, True, False),
                                            ("long", 4, False, False)):
            with self.subTest(kind=kind, level=level, burned=burned):
                items = publish.checklist(P, level, kind, burned)
                self.assertEqual(any(BURNED_CHECK in c for c in items), listed, items)
                self.assertIn("Keep the original recording until the video is published", items)


class LongMain(unittest.TestCase):
    """End to end: a long video at level 1 (no cover) with chapters, plan.json and ff.probe stubbed (Main)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.bin = os.path.join(d, "bin"); os.mkdir(self.bin)
        self.duration = 71.0
        self.vdir = os.path.join(d, "long-video"); os.mkdir(self.vdir)
        self.video = os.path.join(self.vdir, "final.mp4"); open(self.video, "w").close()
        self.write("meta.json", long_meta(lang="pt"))
        self.write("preset.json", {"base": "presets/youtube-horizontal.json"})
        self.write("edit.json", {"level": 1, "chapters": LONG_CHAPTERS})
        self.write("plan.json", LONG_PLAN)
        self.out = os.path.join(self.vdir, "publish.md")

    def tearDown(self):
        self.tmp.cleanup()

    write = Main.write
    offline = Main.offline
    run_main = Main.run_main

    def read(self):
        with open(self.out, encoding="utf-8") as f: return f.read()

    def test_the_description_carries_the_chapters(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertIn("O que voce leva do video.\n\n" + "\n".join(STAMPS) + "\n\n#InteligenciaArtificial", txt)
        self.assertIn("its 4 timestamps make the video's chapters", txt)
        self.assertNotIn("Shorts", txt)
        self.assertNotIn("## Cover", txt)
        self.assertNotIn("TikTok", txt)

    def test_a_long_series_part_has_no_shorts_step(self):
        self.write("meta.json", long_meta(lang="pt", series=SERIES))
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertIn("## Series", txt)
        self.assertNotIn("Related video", txt)

    def test_refused_chapters_are_a_warning_without_timestamps(self):
        self.write("edit.json", {"level": 1, "chapters": LONG_CHAPTERS[:2]})
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertIn("chapters refused", txt)
        self.assertNotIn("0:16 Setup", txt)

    def test_at_level_2_the_srt_and_the_chapters_both_reach_publish_md(self):
        self.write("edit.json", {"level": 2, "lang": "pt", "chapters": LONG_CHAPTERS})
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: a long video's subtitles are missing: captions.pt.srt", out)
        self.write("captions.pt.srt", Main.SRT)  # written after plan.json: fresh
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertIn("\n".join(STAMPS), txt)
        self.assertIn("- `captions.pt.srt`: upload it as the video's subtitles", txt)
        self.assertNotIn(BURNED_CHECK, txt)
        self.write("edit.json", {"level": 2, "lang": "pt", "chapters": LONG_CHAPTERS, "burn_captions": True})
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("TikTok", self.read())

    def custom_preset(self, edit):
        Q = copy.deepcopy(P)
        edit(Q)
        path = os.path.join(self.tmp.name, "publish.json")
        with open(path, "w", encoding="utf-8") as f: json.dump(Q, f)
        return self.run_main("--preset", path)

    def test_the_chapter_rules_come_from_the_preset_given(self):
        rc, out = self.custom_preset(lambda Q: Q["limits"]["youtube"]["chapters"].update(min_count=5))
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertIn("4 chapter(s): YouTube needs at least 5", txt)
        self.assertNotIn("0:16 Setup", txt)

    def test_a_preset_without_chapter_limits_is_an_error_not_a_traceback(self):
        rc, out = self.custom_preset(lambda Q: Q["limits"]["youtube"].pop("chapters"))
        self.assertEqual(rc, 1)
        self.assertIn("ERROR: ", out)
        self.assertIn("limits.youtube.chapters", out)
        self.assertFalse(os.path.exists(self.out))

    def test_a_final_video_from_another_plan_is_an_error(self):
        self.duration = 90.0
        rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("rendered from another plan", out)
        self.assertFalse(os.path.exists(self.out))

    def test_a_short_never_reads_its_chapters(self):
        os.remove(os.path.join(self.vdir, "preset.json")); os.remove(os.path.join(self.vdir, "plan.json"))
        M = meta(lang="pt"); del M["cover"]
        self.write("meta.json", M)  # a short's, with its TikTok fields
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        txt = self.read()
        self.assertNotIn("0:00 Intro", txt)
        self.assertIn("not verified for Shorts", txt)


if __name__ == "__main__":
    unittest.main()
