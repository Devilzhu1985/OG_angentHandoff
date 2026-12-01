"""ue_import_mesh.py with a stub `unreal` - proves the manifest is read and the
dry-run path walks every set without touching a real editor.

Not a substitute for running it in Unreal. It catches the things that break
before Unreal is involved: bad JSON handling, wrong key names, a control-flow
typo, an import-time NameError.
"""
import json
import os
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PASS = FAIL = 0


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


class Any:
    def __init__(self, name="any"):
        self._name = name

    def __getattr__(self, k):
        return Any("%s.%s" % (self._name, k))

    def __call__(self, *a, **k):
        return Any("%s()" % self._name)

    def __bool__(self):
        return True

    def __int__(self):
        return 0

    def __len__(self):
        return 1

    def __iter__(self):
        return iter([])


class Obj:
    """A stand-in asset: properties return plausible values."""
    def __init__(self):
        self.saved = []
        self.overrides = {}      # what a real instance would hold

    def set_editor_property(self, k, v):
        return None

    def get_editor_property(self, k, default=None):
        if k == "texture_parameter_values":
            return [Override(n, t) for n, t in self.overrides.items()]
        if "size" in k:
            return 1024
        return Any(k)

    def get_path_name(self):
        return "/Game/Stub/Tex.Tex"

    def blueprint_get_size_x(self):
        return 1024

    def blueprint_get_size_y(self):
        return 1024


class Override:
    """One entry of texture_parameter_values."""
    def __init__(self, name, tex):
        self.name, self.tex = name, tex

    def get_editor_property(self, k):
        return self if k == "parameter_info" else self.name if k == "name" else self.tex


class EAL:
    def __init__(self):
        self.saved = []
        self.exists = set()
        self.on_save = None

    def does_asset_exist(self, p):
        return p in self.exists

    def load_asset(self, p):
        return Obj()

    def save_asset(self, p, only_if_is_dirty=False):
        self.saved.append(p)
        if self.on_save:
            self.on_save(p)
        return True


class CDO:
    """Stand-in for the editor settings object that holds bSCCAutoAddNewFiles."""
    def __init__(self):
        self.v = {"bSCCAutoAddNewFiles": True}

    def get_editor_property(self, k):
        return self.v.get(k, False)

    def set_editor_property(self, k, v):
        self.v[k] = v


class MEL:
    PARAMS = ["BaseColor Map", "Normal Map",
              "Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)"]

    def get_texture_parameter_names(self, parent):
        return list(self.PARAMS)

    def get_scalar_parameter_names(self, parent):
        return ["MetalnessThreshold"]

    def set_material_instance_parent(self, mi, parent):
        return None

    def set_material_instance_texture_parameter_value(self, mi, name, tex):
        if not isinstance(name, str):
            raise TypeError("name")
        mi.overrides[name] = tex
        self.last = mi
        return False             # really does return False on success

    def set_material_instance_scalar_parameter_value(self, mi, name, v):
        return None

    def get_material_instance_scalar_parameter_value(self, mi, name):
        return 0.2

    def update_material_instance(self, mi):
        return None


class Slot:
    def __init__(self, name):
        self.name, self.mi = name, None

    def get_editor_property(self, k):
        return self.name

    def set_editor_property(self, k, v):
        self.mi = v


def fake_unreal():
    u = types.ModuleType("unreal")
    eal = EAL()
    mel = MEL()
    for name in ("TextureCompressionSettings", "TextureGroup", "TextureMipGenSettings",
                 "FbxImportUI", "FBXImportType", "AssetImportTask", "TextureFactory",
                 "MaterialInstanceConstant", "MaterialInstanceConstantFactoryNew",
                 "MeshNaniteSettings", "StaticMeshEditorSubsystem",
                 "EditorStaticMeshLibrary", "SourceControl", "Paths"):
        setattr(u, name, Any(name))
    u.EditorAssetLibrary = eal
    u.MaterialEditingLibrary = mel

    class Tools:
        def import_asset_tasks(self, tasks):
            return None

        def create_asset(self, name, folder, cls, factory):
            return Obj()
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=lambda: Tools())
    u.log = lambda *a, **k: None
    u.Paths.convert_relative_path_to_full = lambda p: "/tmp/Content/"
    u.SourceControl.check_out_file = lambda p: True
    u.SourceControl.last_error_msg = lambda: ""
    u.SourceControl.query_file_state = lambda p: Any("state")
    u.find_object = lambda a, b: CDO()
    u.get_editor_subsystem = lambda cls: None
    return u, eal


def main():
    tmp = tempfile.mkdtemp(prefix="meshue_")
    try:
        u, eal = fake_unreal()
        sys.modules["unreal"] = u
        import ue_import_mesh as im

        print("== module level ==")
        check("default parent is the Props template",
              im.DEFAULT_MI_PARENT.endswith("/GenericShaders/MT_Props_MS"),
              im.DEFAULT_MI_PARENT)
        check("texture params wired", im.TEX_PARAMS["sro"].startswith("Surface map"),
              im.TEX_PARAMS["sro"])
        check("nanite default", im.CONFIG["dry_run"] is True)

        print("== dry run over a manifest ==")
        for n, suf in (("CounterKiosk", "_D"), ("CounterKiosk", "_N"),
                       ("CounterKiosk", "_SRO")):
            with open(os.path.join(tmp, "T_Props_Kitchen" + n + suf + ".png"), "wb") as f:
                f.write(b"\x89PNG")
        with open(os.path.join(tmp, "Kiosk.fbx"), "wb") as f:
            f.write(b"x")
        man = {"tool": "MeshImporter", "version": "1.0.0", "sets": [{
            "key": "m000", "mesh": "SM_Props_Kitchen_CounterKiosk_01",
            "mesh_dir": "/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/Mesh",
            "fbx": os.path.join(tmp, "Kiosk.fbx"),
            "textures": [{"key": "m000_CounterKiosk", "base": "T_Props_Kitchen_CounterKiosk_01",
                          "dir": "/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/Textures",
                          "packed_suffix": "_SRO",
                          "files": {"color": os.path.join(tmp, "T_Props_KitchenCounterKiosk_D.png"),
                                    "normal": os.path.join(tmp, "T_Props_KitchenCounterKiosk_N.png"),
                                    "sro": os.path.join(tmp, "T_Props_KitchenCounterKiosk_SRO.png")}}],
            "mi": [{"key": "m000_CounterKiosk", "name": "MI_Props_Kitchen_CounterKiosk_01",
                    "dir": "/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    "base": "T_Props_Kitchen_CounterKiosk_01", "packed_suffix": "_SRO"}]}]}
        mpath = os.path.join(tmp, "manifest.json")
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(man, f, indent=2)
        res_file = os.path.join(tmp, "result.json")
        s = im.run(manifest=mpath, mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                   dry_run=True, result_file=res_file, quiet=True)
        check("run ok", s.get("ok") is True, s.get("error"))
        check("dry flagged", s["dry_run"] is True)
        check("one set handled", len(s["sets"]) == 1, s["sets"])
        check("nothing saved on a dry run", eal.saved == [], eal.saved)
        roles = [a["role"] for a in s["assets"]]
        check("colour imported", "color" in roles, roles)
        check("normal imported", "normal" in roles, roles)
        check("packed imported", "sro" in roles, roles)
        check("mesh imported", "mesh" in roles, roles)
        check("mi made", "material" in roles, roles)
        check("result file written", os.path.isfile(res_file))
        check("all would-create", all(a["action"].startswith("would")
                                      for a in s["assets"]),
              [a["action"] for a in s["assets"]])

        print("== a bad folder is refused ==")
        man["sets"][0]["mesh_dir"] = "/Game/Elsewhere/Mesh"
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(man, f)
        s2 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=True, quiet=True)
        check("refusal recorded as an error", s2.get("ok") is False, s2.get("ok"))
        check("no mesh asset", not any(a["role"] == "mesh" and a["ok"]
                                       for a in s2["assets"]),
              [a for a in s2["assets"] if a["role"] == "mesh"])

        print("== a normal lost on save is noticed and put back ==")
        man["sets"][0]["mesh_dir"] = \
            "/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/Mesh"
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(man, f)
        mel = u.MaterialEditingLibrary
        hits = []

        def lose_once(p):
            if "/MI/" in p and not hits:
                hits.append(p)
                mel.last.overrides.pop("Normal Map", None)
        eal.on_save = lose_once
        s4 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=False, quiet=True)
        check("noticed", any("lost Normal Map" in l for l in s4["lines"]), s4["lines"])
        check("put back", "Normal Map" in mel.last.overrides, mel.last.overrides)
        check("no warning left", not any("no N map" in w for w in s4["warnings"]), s4["warnings"])

        def lose_always(p):
            if "/MI/" in p:
                mel.last.overrides.pop("Normal Map", None)
        eal.on_save = lose_always
        s5 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=False, quiet=True)
        check("can't fix it: says so", any("no N map" in w for w in s5["warnings"]), s5["warnings"])
        check("and doesn't claim it wired", not any("N->Normal" in l for l in s5["lines"]),
              s5["lines"])
        eal.on_save = None

        print("== the p4 add undo gets paths Perforce can use ==")

        class State:
            def get_editor_property(self, k):
                return k == "is_added"
        keep = u.SourceControl.query_file_state
        u.SourceControl.query_file_state = lambda p: State()
        s6 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=False, quiet=True, add_to_p4=False)
        u.SourceControl.query_file_state = keep
        check("adds are listed", len(s6["unexpected_add"]) == 5, s6["unexpected_add"])
        check("as disk files, not /Game paths",
              all(p.endswith(".uasset") and "/Game/" not in p for p in s6["unexpected_add"]),
              s6["unexpected_add"])
        u.SourceControl.query_file_state = lambda p: State()
        s7 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=False, quiet=True, add_to_p4=True)
        u.SourceControl.query_file_state = keep
        check("box ticked: nothing to undo", s7["unexpected_add"] == [], s7["unexpected_add"])

        print("== slots: position in the table, not position in the run ==")
        mats = [Slot("a"), Slot("b")]

        class Mesh(Obj):
            def get_editor_property(self, k, default=None):
                return mats if k == "static_materials" else Obj.get_editor_property(self, k)
        one, two = Obj(), Obj()
        R = im._Run(True)
        im._assign(R, Mesh(), [(two, "", 1)], "/Game/M", False)
        check("second set stays on slot 1", mats[1].mi is two and mats[0].mi is None,
              (mats[0].mi, mats[1].mi))

        print("== write path: saves textures, mesh and MI ==")
        eal.saved.clear()
        man["sets"][0]["mesh_dir"] = \
            "/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/Mesh"
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(man, f)
        s3 = im.run(manifest=mpath,
                    mi_root="/Game/OG2/IMMOArts/Environments/Props/Common/Kitchen/MI",
                    dry_run=False, quiet=True)
        check("write ok", s3.get("ok") is True, s3.get("error"))
        check("textures saved", sum(1 for p in eal.saved if "_D" in p or "_N" in p
                                    or "_SRO" in p) == 3, eal.saved)
        check("mesh saved", any("SM_Props_Kitchen_CounterKiosk_01" in p
                                for p in eal.saved), eal.saved)
        check("mi saved", any("MI_Props_Kitchen_CounterKiosk_01" in p
                              for p in eal.saved), eal.saved)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
