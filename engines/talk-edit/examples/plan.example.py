# Talk Edit plan. Copy to projects/<name>/plan.py and fill it from transcripts/<key>.txt.
# Times are SOURCE seconds; "@m12.5" anchors a graphic to source m at 12.5 s.

KEEP = [
    # hook: the strongest line first
    ("m", 58.44, 61.36),    # You don't need more time. You just need more system.
    # then the story, in the order it should be told
    ("m", 31.94, 36.00),    # We can't fight AI anymore.
    ("m", 146.36, 154.90),  # Imagine being able to trigger your work and watch it get done.
    ("f", 1.40, 10.20),     # (second source) This is one of my channels my system manages.
]

DROP = [
    ("m", 150.80),          # like (filler)
]

START_AT = []               # (key, first word start, verified cut time) from jointest

PHRASE_FIXES = [("chat gpt", "ChatGPT|"), ("11 labs", "ElevenLabs|")]
FIXES = [("ai", "AI"), ("mp4", "MP4")]
HL = ["time", "system", "ai", "done"]

THEME = {"accent": "#e66d46"}

OVERLAYS = [
    {"t": "kicker", "s": "@m58.44", "e": "@m36.00", "text": "YOUR BRAND"},
    {"t": "headline", "s": "@m31.94", "e": "@m36.00", "lines": ["We can't", "fight AI."], "accent": 1},
    {"t": "terminal", "s": "@m151.10", "e": "@m154.90", "title": "~/project", "lines": [
        "> edit my talk", "✓ transcribed", "✓ picked the best moments", "✓ rendered 1080×1920"]},
    {"t": "flow", "s": "@f1.40", "e": "@f10.20", "at": ["@f2.0", "@f4.5", "@f7.0", "@f9.5"],
     "title": "HOW IT WORKS", "steps": ["Idea", "Script", "Edit"], "verdict": "Done", "good": True},
    {"t": "endcard", "s": "@f9.00", "e": "END", "kicker": "COMING SOON", "title": "Follow for\nmore",
     "rows": ["NEW VIDEO EVERY WEEK"], "cta": "FOLLOW", "handle": "@yourhandle"},
]

SFX = [
    {"s": "@m58.44", "src": "impact/impact-01.mp3", "vol": 0.3},   # from production-assets sfx/
    {"s": "@m31.94", "src": "whoosh/whoosh-01.mp3", "vol": 0.35},
]
