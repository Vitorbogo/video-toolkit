"""Hook guard.py: only what is local and free in HyperFrames gets through.

    bin/test tests.test_guard_hyperframes
"""
import importlib.util, os, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("guard", os.path.join(ROOT, ".claude", "hooks", "guard.py"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

HF = "npx hyperframes@0.9.16 "


class HyperFrames(unittest.TestCase):
    def test_local_and_free_passes(self):
        for c in ["init illustration --example blank --non-interactive --skip-skills --resolution square", "lint",
                  "snapshot --at 4,8.3", "render -o ../illustration.mp4", "docs gsap", "telemetry disable",
                  "preview --background", "transcribe audio.wav", "tts 'hi'", "--help"]:
            self.assertIsNone(guard.check(HF + c), c)
        self.assertIsNone(guard.check("cd videos/x/illustration && npx hyperframes render -o a.mp4"))

    def test_paid_or_cloud_blocks(self):
        for c in ["auth login", "auth status", "billing", "billing add-credits", "cloud render", "lambda deploy",
                  "cloudrun deploy", "publish", "templates pull finance", "reverse x.mp4", "catch-up",
                  "transcribe a.wav --engine heygen", "tts hi --engine=heygen", "skills update style-sampling",
                  "skills update reverse-any-video"]:
            self.assertIsNotNone(guard.check(HF + c), c)
        self.assertIsNotNone(guard.check("npx hyperframes auth login"))
        self.assertIsNotNone(guard.check("cd x && npx -y hyperframes@latest cloud render"))

    def test_snapshot_describe_blocks(self):
        for c in ["snapshot --at 4 --describe", "snapshot --describe 'is it ok?'"]:
            self.assertIsNotNone(guard.check(HF + c), c)
        self.assertIsNone(guard.check(HF + "snapshot --at 4,8"))


if __name__ == "__main__":
    unittest.main()
