"""Self-check for the cut logic (no media, no whisper). Run: py test_talkedit.py"""
import numpy as np
import talkedit as te


def words(*spec):
    return [{"w": w, "s": s, "e": e} for w, s, e in spec]


def test_cut():
    W = {"m": words(("You", 1.0, 1.2), ("um", 1.3, 1.5), ("need", 1.6, 1.9), ("system.", 2.0, 2.6),
                    ("later", 5.0, 5.4), ("words", 5.5, 5.9))}
    env = np.full(800, 500.0)
    env[95:100] = 0         # silence just before "You"
    env[262:268] = 0        # silence just after "system."
    plan = {"KEEP": [("m", 1.0, 2.0)], "DROP": [("m", 1.3)]}
    segs, out, dur = te.plan_segments(W, {"m": env}, plan, 30)
    # the last word is kept by its START time even though its end (2.6) is past the range
    assert [w["w"] for w in out] == ["You", "need", "system."], out
    # the DROP splits the range into two pieces; cuts are frame-aligned
    assert len(segs) == 2, segs
    for s, e, o, k in segs:
        assert abs(s * 30 - round(s * 30)) < 1e-6 and abs(e * 30 - round(e * 30)) < 1e-6
    # first cut snaps into the silence before "You", last one into the silence after "system."
    assert 0.94 <= segs[0][0] <= 1.0 and 2.6 <= segs[-1][1] <= 2.7, segs
    # output timeline is continuous
    assert abs(segs[1][2] - (segs[0][1] - segs[0][0])) < 1e-9
    assert abs(dur - sum(e - s for s, e, o, k in segs)) < 1e-9
    # source anchors map into output time; END maps to the duration
    assert te.to_out("@m1.65", segs, dur) == round(1.65 - segs[1][0] + segs[1][2], 3)
    assert te.to_out("END", segs, dur) == round(dur, 3)
    assert te.to_out(2.5, segs, dur) == 2.5


if __name__ == "__main__":
    test_cut()
    print("ok")
