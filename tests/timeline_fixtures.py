"""Shared plans for the timeline tests (tests/test_timeline.py) and the render.clips golden file.

Each plan is plan.json's list at 30 fps. Times in the comments are recording time unless they say final time.
"""
import copy

FPS = 30


def two(j=None, A_blur=None, B_blur=None):
    """A = 0-2 s, B = 3-6 s (a 1 s silence removed between them); B's first word 0.3 s into it."""
    A = {"s": 0.0, "e": 2.0, "ev": [[0.1, 1.8, "Primeira ideia."]], "wt": [[0.1, 0.6]]}
    B = {"s": 3.0, "e": 6.0, "ev": [[0.3, 1.5, "Agora a segunda."]], "wt": [[0.3, 0.8, 1.1]]}
    if j: B["j"] = j
    if A_blur: A["blur"] = A_blur
    if B_blur: B["blur"] = B_blur
    return [A, B]


PLANS = {
    "on-grid": [{"s": 0.0, "e": 2.0, "ev": [[0.1, 1.8, "Um."]], "wt": [[0.1]], "blur": [[0.5, 1.0, 0, 0, 10, 10]]},
                {"s": 3.0, "e": 4.5, "ev": [[0.0, 1.4, "Dois."]], "wt": [[0.0]], "z": 1.1},
                {"s": 5.0, "e": 7.0, "ev": [[0.2, 1.9, "Três."]], "wt": [[0.2]]}],
    # an old plan: s/e off the frame grid, and an event that ends past the piece's frames
    "off-grid": [{"s": 0.5, "e": 0.913, "ev": [[0, 0.4, "Um {dois}"]]},
                 {"s": 1.2, "e": 1.61, "ev": [[0, 0.4, "três"]], "blur": [[0.1, 0.3, 160, 0, 160, 120]]},
                 {"s": 2.05, "e": 2.62, "z": 1.1, "ev": [[0, 0.5, "quatro"]]},
                 {"s": 3.0, "e": 4.01, "ev": [[0, 1.01, "cinco"]]}],
    # A's blur sits only in the footage the J-cut borrows (2.05-2.3 s, after A's end)
    "jcut-both": two([0.5, "both"], A_blur=[[2.05, 2.3, 0, 0, 10, 10]]),
    "jcut-slide": two([0.5, "slide"], A_blur=[[0.0, 2.5, 0, 0, 10, 10]]),
    "jcut-camera": two([0.5, "camera"]),
    # B's blur sits only in the footage the L-cut borrows (before B's start)
    "lcut": two([-0.5, "both"], B_blur=[[-0.4, -0.1, 0, 0, 10, 10]]),
    "lcut-camera": two([-0.5, "camera"]),
    # an off-grid lead (an old or hand-written plan): quantized to whole frames
    "jcut-off-grid-lead": two([0.51, "both"]),
}


def plan(name):
    return copy.deepcopy(PLANS[name])


def many(k=20, d=2.2027, gap=1.0):
    """k pieces of d s (off the 30 fps grid by 0.08 frame each), gap s of recording removed between them."""
    return [{"s": round(i * (d + gap), 6), "e": round(i * (d + gap) + d, 6), "ev": [[0.1, d - 0.1, f"Frase {i}."]]}
            for i in range(k)]
