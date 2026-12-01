"""Screenshot the Mesh Importer with a sample set loaded (for review only)."""
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image, ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tkinter as tk                        # noqa: E402
import mesh_importer_gui as g               # noqa: E402

OUT = os.path.join(HERE, "outputs")
os.makedirs(OUT, exist_ok=True)
try:
    from ctypes import windll
    windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


def png(path, rgb, size=(64, 64)):
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = rgb
    Image.fromarray(a, "RGB").save(path)


stage = tempfile.mkdtemp(prefix="_shot_mesh_")
src = os.path.join(stage, "drop")
os.makedirs(src)
for name in ("CounterKiosk_A", "CounterKiosk_B"):
    with open(os.path.join(src, name + ".fbx"), "wb") as f:
        f.write(b"x")
    png(os.path.join(src, name + "_D.png"), (118, 112, 104))
    png(os.path.join(src, name + "_N.png"), (128, 128, 255))
    png(os.path.join(src, name + "_SRO.png"), (36, 150, 240))
with open(os.path.join(src, "Teapot.fbx"), "wb") as f:
    f.write(b"x")
png(os.path.join(src, "Teapot_D.png"), (140, 120, 100))
png(os.path.join(src, "Teapot_N.png"), (128, 128, 255))
png(os.path.join(src, "Teapot_MRA.png"), (40, 130, 225))

root = g.TkinterDnD.Tk() if g.mp._HAVE_DND else tk.Tk()
LANG = sys.argv[1] if len(sys.argv) > 1 else "en"
app = g.App(root, prefs=dict(g.PREF_DEFAULTS, staging=stage, lang=LANG, category="",
                             geometry="1080x750+40+20"), persist=False)
app.add_sources([src])
app.scan(block=True)
app.sets[1].sets[0].include = False
app._where_changed()
app.prepare(block=True)
app.say("dry run: 3 meshes, 3 material instances", "ok")
app.say("staged -> " + str(app.manifest_path), "muted")


def pump(s):
    end = __import__("time").time() + s
    while __import__("time").time() < end:
        root.update()
        __import__("time").sleep(0.02)


root.attributes("-topmost", True)
root.lift()
root.focus_force()
pump(1.5)
root.update()
x, y = root.winfo_rootx(), root.winfo_rooty()
w, h = root.winfo_width(), root.winfo_height()
img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
out = os.path.join(OUT, "mesh_importer_v105_%s.png" % LANG)
img.save(out)
print(out)
root.destroy()
shutil.rmtree(stage, ignore_errors=True)
