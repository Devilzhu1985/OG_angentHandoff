"""og-mesh-decal driver.  python md.py <work_dir> <step> [--apply] [...]

Steps (in order; every step reads <work>/job.json, see job_template.json):
  setup            install cv2 + mapbox_earcut into the skill's _libs (once per machine)
  init             create the work dir + job.json from the template
  survey           [UE, read-only] decal folder -> survey.json, users.json, mi_static.json
  export-classify  [UE, read-only] BaseColor / Opacity PNGs of every decal MI -> tex_png/
  classify         offline: edges.json (hard / borderline / soft ...) + preview sheets in sheets/
  fit              offline: shape-fitted outlines fit_<budget>/ + fit_<big_budget>/ (coverage-checked)
  spec             offline: gym/gym_spec.json (final card list, names, sizes, CNR->POM params)
  export-atlas     [UE, read-only] normals / MRO / authored _H of the selected cards -> tex_png/, flipgreen.json
  atlas            offline: 1 x 4K atlas pages D/N/SRO/H + per-card page UVs in atlas/
  fbx              Blender: one card FBX per spec entry -> fbx/
  import           [UE] og-mesh-importer -> <root>/Mesh (dry run unless --apply)
  mi               [UE] import the 4 pages + shared MI on M_Masked_Simple_POM, assign to all cards (--apply)
  gym              [UE] sandbox review level: create/open (only from L_Login / sandbox), standard env, pairs (--apply)
  capture          [UE] top-down/front pair shots + oblique POM on/off -> gym/shots, gym/pom, contact sheets
  cl               P4: new pending CL with every file under <root> (adds), NEVER submits (--apply)
  status           editor up?, current world, last crash, P4 state of <root> and sandbox
Safety: UE writes refuse unless the current world is L_Login or a level in your sandbox /Game/Developers/<you>/ (C5:
4K imports on top of a World Partition map exhausted the D3D12 descriptor heap). After every UE write the sandbox
auto-adds are reverted with p4 revert -k."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL, "scripts")
HOME = os.path.expanduser("~")
_TOOLBUILD = os.path.join(HOME, ".workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe")
# python 3.12 with numpy, scipy, Pillow: env MD_PYTHON > WorkBuddy toolbuild env > the interpreter running md.py
PY = os.environ.get("MD_PYTHON") or (_TOOLBUILD if os.path.exists(_TOOLBUILD) else sys.executable)
UE_RUN = os.path.join(HOME, ".workbuddy/skills/og-texture-pipeline/scripts/ue_run.py")
CRASH = os.path.join(HOME, ".workbuddy/skills/og-texture-pipeline/scripts/check_last_crash.py")
MS_UE = os.path.join(HOME, ".workbuddy/skills/og-material-swap/scripts/ue")
IMPORTER = os.path.join(HOME, ".workbuddy/skills/og-mesh-importer/scripts/mesh_import_cli.py")
LIGHT_WORLDS = ("/Game/OG2/IMMOArts/Maps/Login/L_Login",)
SWITCHES = ["Use MRO map", "Use Parallax Occlusion Mapping", "Use Triplanar UV", "Use SphericalUV",
            "Opacity Map - UseSeparate UV", "Opacity Map - Use Triplanar UV", "UseBaseColorMap", "UseNormalMap",
            "Use OpacityMap", "Use OpacityNoise", "Use SphereEdgeFade", "Use HeightBlending", "Use AngleFade",
            "Use DepthFade", "UsePuddleRipple", "Use RoughnessMap", "OpacityMap Invert", "BaseColor-AlphaControl",
            "OpacityControl", "UseEmissive", "SplineEdgeFade", "UV - Adjust", "HeightMap Invert",
            "World or Tangent Space Normal", "MRO - Use Roughness Adjust"]


# ------------------------------------------------------------------ helpers
def die(msg):
    print("ERROR:", msg)
    sys.exit(1)


def load_job(work):
    p = os.path.join(work, "job.json")
    if not os.path.exists(p):
        die("no job.json in %s - run: md.py %s init" % (work, work))
    return json.load(open(p, encoding="utf-8"))


JOB = {}


def sandbox_root(job=None):
    """/Game/Developers/<user>/ of the job's sandbox (all sandbox writes / map switches are limited to it)."""
    sb = (job or JOB).get("sandbox", "/Game/Developers/hongczhu/MeshDecal_Pilot")
    parts = sb.strip("/").split("/")
    if len(parts) < 3 or parts[:2] != ["Game", "Developers"]:
        die("job.json sandbox must be /Game/Developers/<you>/<folder>, got %s" % sb)
    return "/" + "/".join(parts[:3]) + "/"


def env(work):
    e = dict(os.environ, MSYS_NO_PATHCONV="1", MD_WORK=work, PYTHONIOENCODING="utf-8")
    if JOB.get("uproject"):
        e["OG_UPROJECT"] = JOB["uproject"]
    return e


def run(cmd, work, check=True, capture=False):
    print(">", " ".join(str(c) for c in cmd)[:240])
    r = subprocess.run([str(c) for c in cmd], env=env(work), capture_output=capture, text=True, encoding="utf-8",
                       errors="replace")
    if check and r.returncode != 0:
        if capture:
            print(r.stdout[-3000:], r.stderr[-3000:])
        die("command failed (rc %s)" % r.returncode)
    return r


def ue(work, module, params, timeout=900):
    """run one in-editor module, return its result dict; stops on 'no editor' / crash."""
    r = run([PY, UE_RUN, module, json.dumps(params), "--timeout", timeout], work, check=False, capture=True)
    out = r.stdout.strip()
    try:
        return json.loads(out[out.index("{"):])
    except ValueError:
        print(out[-2000:], r.stderr[-2000:])
        crash = run([PY, CRASH] + crash_args(), work, check=False, capture=True).stdout
        print(crash[:1500])
        die("editor call failed for %s - if the editor is gone, read the crash above, log it in "
            "og-texture-pipeline/references/ue-crash-log.md and do NOT retry blindly" % os.path.basename(module))


def crash_args():
    return ["--project", os.path.dirname(JOB["uproject"])] if JOB.get("uproject") else []


def offline(work, script, extra_env=None):
    e = env(work)
    e.update(extra_env or {})
    print("> offline", script, extra_env or "")
    r = subprocess.run([PY, os.path.join(SCRIPTS, "offline", script)], env=e)
    if r.returncode:
        die("%s failed" % script)


def world(work):
    return ue(work, os.path.join(MS_UE, "probe_world.py"), {}, 300).get("world", "").split(".")[0]


def require_light_world(work, need_map=None):
    w = world(work)
    if need_map and w != need_map:
        die("current world is %s - open %s first (scripts never switch away from a WP map)" % (w, need_map))
    if not (w in LIGHT_WORLDS or w.startswith(sandbox_root())):
        die("current world is %s - open L_Login or the sandbox gym level first (crash C5 guard)" % w)
    return w


def p4(job, *args, check=False):
    p = job.get("p4", {})
    cmd = [p.get("exe", r"C:\Program Files\Perforce\p4.exe"), "-p", p.get("port", "og2-usproxy.ces.qq.com:8666"),
           "-u", p.get("user", "hongczhu"), "-c", p.get("client", "hongczhu_HONGCZHU-PC2_OG2IMMO")] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        die("p4 %s: %s" % (args[0], r.stderr))
    return r.stdout


def disk(job, game_path):
    return os.path.join(job.get("content_dir", r"D:\OG2\MMO\UE5\IMMO_Client\Content"),
                        game_path.replace("/Game/", "", 1)).replace("\\", "/")


def revert_sandbox_adds(job):
    sb = job.get("sandbox", "/Game/Developers/hongczhu/MeshDecal_Pilot")
    opened = [l for l in p4(job, "opened", disk(job, sb) + "/...").splitlines() if l.startswith("//")]
    if opened:
        if any(" - add " not in l for l in opened):
            print("WARN: sandbox has non-add opens, left alone:", [l for l in opened if " - add " not in l][:3])
        p4(job, "revert", "-k", disk(job, sb) + "/...")
        print("p4: reverted -k %d sandbox auto-adds" % len(opened))


def export_textures(work, assets, sub="tex_png"):
    have = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(work, sub))} if os.path.isdir(
        os.path.join(work, sub)) else set()
    todo = sorted(a for a in set(assets) if a and a.split("/")[-1].split(".")[0] not in have)
    print("export %d textures (%d already there)" % (len(todo), len(set(assets)) - len(todo)))
    for i in range(0, len(todo), 8):          # C5 guard: small batches
        r = ue(work, "probe_assets", {"assets": todo[i:i + 8], "out_dir": os.path.join(work, sub).replace("\\", "/"),
                                      "tag_from_folder": False}, 900)
        bad = [x["asset"] for x in r.get("items", []) if x.get("exported") == "export failed"]
        if bad:
            print("WARN export failed:", bad)


# ------------------------------------------------------------------ steps
def s_setup(work, job, apply):
    libs = os.path.join(SKILL, "_libs")
    try:
        sys.path.insert(0, libs)
        import cv2  # noqa: F401
        import mapbox_earcut  # noqa: F401
        print("cv2 + mapbox_earcut present in", libs)
    except ImportError:
        run([PY, "-m", "pip", "install", "--no-deps", "-q", "--target", libs, "opencv-python-headless",
             "mapbox_earcut"], work)


def s_init(work, job, apply):
    os.makedirs(work, exist_ok=True)
    dst = os.path.join(work, "job.json")
    if os.path.exists(dst):
        print("job.json exists:", dst)
    else:
        shutil.copy(os.path.join(SKILL, "job_template.json"), dst)
        print("created", dst, "- edit source_folder / root / names before 'survey'")


def s_survey(work, job, apply):
    src = job["source_folder"]
    ue(work, os.path.join(SCRIPTS, "ue", "probe_decal_folder.py"),
       {"folder": src, "masters_root": "/Game/OG2/IMMOArts/Materials", "out_path": os.path.join(work, "survey.json")})
    sv = json.load(open(os.path.join(work, "survey.json"), encoding="utf-8"))
    req = os.path.join(work, "_users_req.json")
    json.dump({"assets": sorted(sv["mis"]) + sorted(sv["meshes"]) + sorted(sv["bps"]),
               "out_path": os.path.join(work, "users.json")}, open(req, "w"))
    ue(work, os.path.join(SCRIPTS, "ue", "probe_users.py"), {"req_file": req})
    req = os.path.join(work, "_static_req.json")
    json.dump({"mis": sorted(sv["mis"]), "switches": SWITCHES, "out_path": os.path.join(work, "mi_static.json")},
              open(req, "w"))
    ue(work, os.path.join(SCRIPTS, "ue", "probe_mi_static.py"), {"req_file": req})
    roots = {}
    for v in sv["mis"].values():
        roots[v["root"].split("/")[-1]] = roots.get(v["root"].split("/")[-1], 0) + 1
    print("MIs %d, roots %s, meshes %d, BPs %d" % (len(sv["mis"]), roots, len(sv["meshes"]), len(sv["bps"])))


def s_export_classify(work, job, apply):
    sv = json.load(open(os.path.join(work, "survey.json"), encoding="utf-8"))
    tex = [t for v in sv["mis"].values() for k, t in v["tex"].items()
           if k in ("BaseColor Map", "BaseColor", "Opacity Map", "OpacityNoiseMap")]
    export_textures(work, tex)


def s_classify(work, job, apply):
    offline(work, "classify_edges.py")
    offline(work, "make_sheets.py")
    e = json.load(open(os.path.join(work, "edges.json"), encoding="utf-8"))
    for v in ("hard", "borderline", "soft", "no-mask", "card", "other"):
        n = [k for k, r in e.items() if r["verdict"] == v]
        print("%-10s %3d  %s" % (v, len(n), ", ".join(x[3:] for x in n[:12]) + (" ..." if len(n) > 12 else "")))
    print("sheets in", os.path.join(work, "sheets"), "- show them to the user, put verdict fixes in overrides.json")


def s_fit(work, job, apply):
    e = json.load(open(os.path.join(work, "edges.json"), encoding="utf-8"))
    names = [n for n, r in e.items() if r["verdict"] in ("hard", "borderline") or n in job.get("add", [])]
    for b in (job.get("tri_budget", 96), job.get("tri_budget_big", 400)):
        r = subprocess.run([PY, os.path.join(SCRIPTS, "offline", "fit_mesh.py")] + names,
                           env=dict(env(work), FIT_BUDGET=str(b)), capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            die("fit_mesh failed")
        rows = [ast.literal_eval(l) for l in r.stdout.splitlines() if l.startswith("(")]
        lost = [x[0] for x in rows if len(x) > 4 and x[4]]
        print("budget %d: %d fitted, lost visible texels in %s" % (b, len(rows), lost or "none"))


def s_spec(work, job, apply):
    offline(work, "gym_spec.py")


def s_export_atlas(work, job, apply):
    spec = json.load(open(os.path.join(work, "gym", "gym_spec.json"), encoding="utf-8"))
    tex = {t for s in spec for t in s["tex"].values()}
    hs = set()
    for s in spec:
        b = s["tex"].get("BaseColor Map", "")
        if b.endswith("_D"):
            h = b[:-2] + "_H"
            if os.path.exists(disk(job, h) + ".uasset"):
                hs.add(h)
    export_textures(work, sorted(tex | hs))
    nrm = sorted({s["tex"]["Normal Map"] for s in spec if "Normal Map" in s["tex"]})
    req = os.path.join(work, "_flip_req.json")
    json.dump({"textures": nrm, "out_path": os.path.join(work, "flipgreen.json")}, open(req, "w"))
    ue(work, os.path.join(SCRIPTS, "ue", "probe_flipgreen.py"), {"req_file": req})
    print("authored height maps found:", [h.split("/")[-1] for h in sorted(hs)])


def s_atlas(work, job, apply):
    offline(work, "atlas_build.py", {"MD_POM_DEPTH_CM": str(job.get("pom_depth_cm", 4.0))})
    a = json.load(open(os.path.join(work, "atlas", "atlas.json")))
    print("density %.0f px/m, fill %.0f%%, POM intensity %.5f (= %s cm), flat: %s" % (
        a["density_px_per_cm"] * 100, a["fill_p00"] * 100, a["pom_intensity_uv"], a.get("pom_depth_cm"),
        [x[3:] for x in a.get("flat_pieces", [])]))


def s_fbx(work, job, apply):
    out = os.path.join(work, "fbx")
    if os.path.isdir(out):
        for f in os.listdir(out):
            if f.endswith(".fbx"):
                os.remove(os.path.join(out, f))
    r = run([job.get("blender", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"), "-b",
             "--factory-startup", "--python", os.path.join(SCRIPTS, "blender", "build_cards_fbx.py")], work,
            capture=True)
    print([l for l in r.stdout.splitlines() if l.startswith("CARDS") or "Error" in l])


def s_import(work, job, apply):
    fbx = os.path.join(work, "fbx")
    scan = run([PY, IMPORTER, "scan", fbx], work, capture=True).stdout
    args = []
    for line in scan.splitlines():
        m = re.match(r"^\[x\]\s+(\d+)\s+.*?([^\\/]+)\.fbx\s*$", line.strip())
        if m:
            args += ["--name", "%s=%s" % (m.group(1), m.group(2))]
    if not args:
        die("importer found no FBX in %s" % fbx)
    if apply:
        require_light_world(work)
    cmd = [PY, IMPORTER, "import", fbx] + args + ["--root", job["root"], "--no-mi", "--no-nanite"] + (
        ["--apply"] if apply else [])
    out = run(cmd, work, capture=True).stdout
    acts = {}
    for l in out.splitlines():
        if l.startswith("  mesh"):
            k = " ".join(l.split()[1:3])
            acts[k] = acts.get(k, 0) + 1
    print(acts, [l for l in out.splitlines() if "done -" in l or "still marked" in l or "ok:" in l])
    if apply:
        revert_sandbox_adds(job)


def s_mi(work, job, apply):
    a = json.load(open(os.path.join(work, "atlas", "atlas.json")))
    spec = json.load(open(os.path.join(work, "gym", "gym_spec.json"), encoding="utf-8"))
    root = job["root"].rstrip("/")
    mi_path = "%s/MI/%s" % (root, job.get("mi_name", "MI_Props_Common_MeshDecal_Atlas01"))
    params = {"mode": "import", "pages_dir": os.path.join(work, "atlas", "pages").replace("\\", "/"),
              "parent": job.get("master", "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Masked_Simple_POM"),
              "pom_intensity": a["pom_intensity_uv"], "pom_steps": job.get("pom_steps", 56),
              "pom_ref": job.get("pom_ref", 0.5), "tex_dest": root + "/Textures",
              "tex_name": job.get("tex_name", "T_Props_Common_MeshDecal_Atlas01_%s"), "mi_path": mi_path,
              "sandbox_root": sandbox_root(job)}
    print("plan:", json.dumps(params, indent=1))
    if not apply:
        print("dry run - add --apply")
        return
    require_light_world(work)
    ue(work, os.path.join(SCRIPTS, "ue", "gc.py"), {})
    r = ue(work, os.path.join(SCRIPTS, "ue", "atlas_ue.py"), params, 1500)
    print(r.get("lines"), r.get("errors"))
    r = ue(work, os.path.join(SCRIPTS, "ue", "atlas_ue.py"),
           {"mode": "assign", "meshes": [s["mesh"] for s in spec], "mi_path": mi_path,
            "sandbox_root": sandbox_root(job)}, 900)
    print(r.get("lines"), r.get("errors"))
    revert_sandbox_adds(job)


def s_gym(work, job, apply):
    sb = job.get("sandbox", "/Game/Developers/hongczhu/MeshDecal_Pilot").rstrip("/")
    gym = sb + "/" + job.get("gym_level", "L_MeshDecal_Gym")
    if not apply:
        print("would build", gym, "- add --apply")
        return
    w = require_light_world(work)
    sr = sandbox_root(job)
    ue(work, os.path.join(MS_UE, "create_review_map.py"), {"folder": sb, "name": gym.split("/")[-1], "sandbox_root": sr})
    if w != gym:
        r = ue(work, os.path.join(MS_UE, "open_sandbox_map.py"), {"map_path": gym, "sandbox_root": sr})
        print(r.get("lines"))
        if world(work) != gym:
            die("could not open %s - ask the user to open it" % gym)
    ground = sb + "/MI/MI_MD_GymGround"
    ue(work, os.path.join(SCRIPTS, "ue", "create_mi.py"),
       {"path": ground, "parent": "/Engine/BasicShapes/BasicShapeMaterial", "vectors": {"Color": [0.22, 0.22, 0.22, 1]}})
    r = ue(work, os.path.join(MS_UE, "setup_review_env.py"),
           {"map_path": gym, "sun_pitch": -40, "sun_yaw": -120, "sandbox_root": sr}, 600)
    print(r.get("lines"))
    r = ue(work, os.path.join(SCRIPTS, "ue", "gym_populate.py"),
           {"spec_path": os.path.join(work, "gym", "gym_spec.json"), "map_path": gym, "ground_mi": ground,
            "sandbox_root": sr}, 900)
    print(r.get("lines"))
    revert_sandbox_adds(job)


def s_capture(work, job, apply):
    sb = job.get("sandbox", "/Game/Developers/hongczhu/MeshDecal_Pilot").rstrip("/")
    gym = sb + "/" + job.get("gym_level", "L_MeshDecal_Gym")
    require_light_world(work, gym)
    spec = json.load(open(os.path.join(work, "gym", "gym_spec.json"), encoding="utf-8"))
    shots = os.path.join(work, "gym", "shots").replace("\\", "/")
    for surf, bias in (("floor", -1.7), ("wall", -1.0)):
        names = [s["name"][3:] for s in spec if s["surface"] == surf]
        if names:
            r = ue(work, os.path.join(SCRIPTS, "ue", "gym_capture.py"),
                   {"map_path": gym, "out_dir": shots, "bias": bias, "names": names, "overview": surf == "floor"}, 1500)
            print(surf, r.get("lines"))
    pick = [s["name"][3:] for s in spec][:8]
    a = json.load(open(os.path.join(work, "atlas", "atlas.json")))
    mi = spec[0]["new_mi"]
    r = ue(work, os.path.join(SCRIPTS, "ue", "gym_capture_pom.py"),
           {"map_path": gym, "out_dir": os.path.join(work, "gym", "pom").replace("\\", "/"), "mi": mi,
            "names": pick, "intensities": [0.0, a["pom_intensity_uv"]]}, 1200)
    print("pom", r.get("lines"))
    from PIL import Image  # contact sheets
    for surf in ("floor", "wall"):
        its = [s for s in spec if s["surface"] == surf]
        if not its:
            continue
        w, cols = 400, 4
        h = w // 2
        rows = (len(its) + cols - 1) // cols
        S = Image.new("RGB", (cols * (w + 6) + 6, rows * (h + 6) + 6), (230, 230, 230))
        for i, s in enumerate(its):
            p = os.path.join(shots, s["name"][3:] + ".png")
            if os.path.exists(p):
                S.paste(Image.open(p).convert("RGB").resize((w, h)), (6 + (i % cols) * (w + 6), 6 + (i // cols) * (h + 6)))
        S.save(os.path.join(work, "gym", "sheet_%s.jpg" % surf), quality=86)
    revert_sandbox_adds(job)
    print("sheets:", os.path.join(work, "gym"))


def s_cl(work, job, apply):
    root = disk(job, job["root"].rstrip("/"))
    files = sorted(os.path.join(dp, f).replace("/", "\\") for dp, _, fs in os.walk(root) for f in fs
                   if f.endswith(".uasset"))
    opened = [l for l in p4(job, "opened", root + "/...").splitlines() if l.startswith("//")]
    print("%d files under %s, %d opened (%d in default)" % (len(files), job["root"], len(opened),
                                                          sum("default change" in l for l in opened)))
    if not apply:
        print("dry run - add --apply to create the CL")
        return
    desc = job.get("cl_description") or ("[MeshDecal] %d mesh-decal assets in %s. NOT submitted - review." % (
        len(files), job["root"]))
    spec = p4(job, "--field", "Description=" + desc, "--field", "Files=", "change", "-o")
    r = subprocess.run(p4_cmd(job) + ["change", "-i"], input=spec, capture_output=True, text=True)
    cl = re.search(r"Change (\d+)", r.stdout)
    if not cl:
        die("could not create CL: %s %s" % (r.stdout, r.stderr))
    cl = cl.group(1)
    if opened:
        p4(job, "reopen", "-c", cl, root + "/...")
    lst = os.path.join(work, "_cl_files.txt")
    open(lst, "w").write("\n".join(files))
    p4(job, "-x", lst, "add", "-c", cl, "-t", "binary+l")
    got = [l for l in p4(job, "opened", "-c", cl).splitlines() if l.startswith("//")]
    print("CL %s: %d files, non-add %d, outside root %d" % (
        cl, len(got), sum(" - add " not in l for l in got),
        sum(job["root"].replace("/Game/", "/Content/", 1) not in l for l in got)))
    revert_sandbox_adds(job)


def p4_cmd(job):
    p = job.get("p4", {})
    return [p.get("exe", r"C:\Program Files\Perforce\p4.exe"), "-p", p.get("port", "og2-usproxy.ces.qq.com:8666"),
            "-u", p.get("user", "hongczhu"), "-c", p.get("client", "hongczhu_HONGCZHU-PC2_OG2IMMO")]


def s_status(work, job, apply):
    t = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
    print("editor:", "UnrealEditor.exe" in t, "| crash reporter:", "CrashReportClient" in t)
    print("python:", PY)
    print(run([PY, CRASH] + crash_args(), work, check=False, capture=True).stdout[:600])
    try:
        print("world:", world(work))
    except SystemExit:
        pass
    for k in ("root", "sandbox"):
        if job.get(k):
            o = [l for l in p4(job, "opened", disk(job, job[k]) + "/...").splitlines() if l.startswith("//")]
            print("p4 opened under %s: %d" % (job[k], len(o)))


STEPS = {"setup": s_setup, "init": s_init, "survey": s_survey, "export-classify": s_export_classify,
         "classify": s_classify, "fit": s_fit, "spec": s_spec, "export-atlas": s_export_atlas, "atlas": s_atlas,
         "fbx": s_fbx, "import": s_import, "mi": s_mi, "gym": s_gym, "capture": s_capture, "cl": s_cl,
         "status": s_status}


def main():
    if len(sys.argv) < 3 or sys.argv[2] not in STEPS:
        print(__doc__)
        sys.exit(2)
    work = os.path.abspath(sys.argv[1])
    step = sys.argv[2]
    apply = "--apply" in sys.argv[3:]
    job = {} if step in ("setup", "init") else load_job(work)
    JOB.update(job)
    STEPS[step](work, job, apply)


if __name__ == "__main__":
    main()
