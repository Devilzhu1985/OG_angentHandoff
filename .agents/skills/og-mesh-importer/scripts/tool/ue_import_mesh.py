"""Mesh Importer - the half that runs INSIDE the Unreal editor.

Called by the GUI through ue_bridge (remote execution) with a manifest written
by mesh_import.py. For every set it

  1. imports the textures (_D / _N / _H / _SRO|_MRO) with the settings the
     project's own env_texture_rules.py enforces
  2. makes a MaterialInstanceConstant on the parent the user chose and wires
     those textures into it
  3. imports the FBX as a StaticMesh, with Nanite on by default
  4. assigns the instances to the mesh's material slots, in the order the sets
     were listed
  5. saves

Perforce: `p4 edit` on an existing read-only asset is fine, but nothing is ever
added and nothing is ever submitted - that is Hong's call. The editor's
"Add New Files when Modified" is switched off for the duration of the run,
because it p4-adds every new asset behind our back.

Self-contained on purpose: the bridge loads this file by path, so it cannot
rely on a sibling module being importable in the editor.
"""
import json
import os
import time

import unreal

TOOL = "MeshImporter"
VERSION = "1.0.6"

CONFIG = dict(dry_run=True, mi_parent="", mi_root="", add_to_p4=False)

# Where assets may be written. Environments covers Props/Building/... trees.
ALLOWED_ROOTS = ("/Game/OG2/IMMOArts/", "/Game/Developers/")
MI_ALLOWED_ROOTS = ("/Game/OG2/IMMOArts/", "/Game/Developers/")

# Props template; its instance chain ends at M_Variation_Simple. Was
# Props/MT_Props_SimpleVariation until the TA deleted it (Nov 2026, change
# 258450..258748) and moved its users to GenericShaders/MT_Props_MS.
DEFAULT_MI_PARENT = ("/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/"
                     "MT_Props_MS")
OLD_MI_PARENTS = tuple(
    "/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/%sMT_Props_SimpleVariation" % d
    for d in ("Props/", "Base/GenericShaders/", "GenericShaders/"))

# The template's texture parameters, in the order the roles are imported.
TEX_PARAMS = {
    "color": "BaseColor Map",
    "normal": "Normal Map",
    "sro": "Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)",
}
# Fallbacks, tried in order, when the parent exposes different names.
CANDIDATES = {
    "color": ["BaseColor", "Base Color", "Diffuse", "Albedo", "Color"],
    "normal": ["Normal", "NormalMap", "Normal Map"],
    "sro": ["Surface", "MRO", "ORM", "SRO", "Mask", "PackedMask", "RMA"],
}
KEYWORDS = {
    "color": ("basecolor", "base color", "albedo", "diffuse", "color"),
    "normal": ("normal",),
    "sro": ("surface", "mro", "orm", "sro", "mask", "spec", "pack", "rma"),
}

SETTINGS = {
    "color": dict(srgb=True,
                  compression_settings=unreal.TextureCompressionSettings.TC_DEFAULT,
                  lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD),
    "height": dict(srgb=False,
                   compression_settings=unreal.TextureCompressionSettings.TC_GRAYSCALE,
                   lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD),
    "normal": dict(srgb=False,
                   compression_settings=unreal.TextureCompressionSettings.TC_NORMALMAP,
                   lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP,
                   flip_green_channel=False),
    "sro": dict(srgb=False,
                compression_settings=unreal.TextureCompressionSettings.TC_MASKS,
                lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD_SPECULAR),
}
ROLE_LABEL = {"color": "D", "normal": "N", "height": "H", "sro": "packed"}

# env_mesh_rules.py: SM_ name, <= 327675 triangles, <= 12 materials.
MAX_TRIANGLES = 327675
MAX_MATERIALS = 12
MAX_TEXTURE_SIZE = 4096          # Hong's limit; mesh_import scales to it before this runs

eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary


# --------------------------------------------------------------------------- #
#  Log / result
# --------------------------------------------------------------------------- #
class _Run:
    def __init__(self, quiet):
        self.quiet = quiet
        self.lines = []
        self.assets = []          # {path, role, action, ok, note, file}
        self.errors = 0
        self.add_to_p4 = False
        self.last_p4 = ""
        self.unexpected_add = []  # .uasset files p4-added although we said not to
        self.warnings = []

    def log(self, m):
        self.lines.append(m)
        if not self.quiet:
            print(m)
        try:
            unreal.log("CONV " + m)
        except Exception:
            pass

    def add(self, path, role, action, ok=True, note="", **extra):
        f = ""
        if path.startswith("/Game/"):
            try:
                f = _asset_file(path)
            except Exception:
                f = ""
        rec = dict(path=path, role=role, action=action, ok=ok, note=note, file=f,
                   p4_added=(note == "p4: marked for add"))
        rec.update(extra)
        self.assets.append(rec)
        if not ok:
            self.errors += 1


def _asset_file(asset_path):
    content = os.path.abspath(unreal.Paths.convert_relative_path_to_full(
        unreal.Paths.project_content_dir()))
    return os.path.join(content, *asset_path[len("/Game/"):].split("/")) + ".uasset"


# --------------------------------------------------------------------------- #
#  Perforce
# --------------------------------------------------------------------------- #
def _checkout_if_needed(R, asset_path):
    """Check out an existing read-only asset. Never submits, never adds."""
    if not eal.does_asset_exist(asset_path):
        return True
    fn = _asset_file(asset_path)
    if os.access(fn, os.W_OK):
        return True
    ok = bool(unreal.SourceControl.check_out_file(fn))
    R.log("    p4 edit %s : %s" % (os.path.basename(fn), "ok" if ok else
                                   unreal.SourceControl.last_error_msg()))
    return ok


_SETTINGS_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO_ADD = "bSCCAutoAddNewFiles"


def _auto_add_cdo():
    return unreal.find_object(None, _SETTINGS_CDO)


class _AutoAdd:
    """Turn the editor's automatic `p4 add` off for the run, restore after."""

    def __init__(self, R, allow):
        self.R, self.allow, self.prev, self.cdo = R, allow, None, None

    def __enter__(self):
        if self.allow:
            return self
        cdo = _auto_add_cdo()
        if cdo is None:
            raise RuntimeError("can't find %s - refusing to import, because new "
                               "files would be p4-added" % _SETTINGS_CDO)
        self.prev = bool(cdo.get_editor_property(_AUTO_ADD))
        if self.prev:
            cdo.set_editor_property(_AUTO_ADD, False)
            if bool(cdo.get_editor_property(_AUTO_ADD)):
                raise RuntimeError("could not turn off auto p4 add - refusing to import")
            self.R.log("auto p4 add: off for this run (was on)")
        self.cdo = cdo
        return self

    def __exit__(self, *exc):
        if self.cdo is not None and self.prev:
            try:
                self.cdo.set_editor_property(_AUTO_ADD, True)
                self.R.log("auto p4 add: restored")
            except Exception as e:
                self.R.log("!! could not restore auto p4 add (%s) - re-enable "
                           "'Add New Files when Modified' in Editor Preferences" % e)
        return False


def _p4_state(path):
    try:
        st = unreal.SourceControl.query_file_state(_asset_file(path))
        return (bool(st.get_editor_property("is_added")),
                bool(st.get_editor_property("is_checked_out")))
    except Exception:
        return None, None


def _p4_note(R, path):
    if not path.startswith("/Game/"):
        R.last_p4 = "not on disk"
        return "   [%s]" % R.last_p4
    added, co = _p4_state(path)
    if added is None:
        R.last_p4 = "p4 state unknown"
    elif added:
        R.last_p4 = "p4: marked for add"
        if not R.add_to_p4:
            # A disk path: this list goes to Perforce, which has never heard
            # of /Game. Given /Game paths the undo found nothing and said done.
            R.unexpected_add.append(_asset_file(path))
    elif co:
        R.last_p4 = "p4: checked out"
    else:
        R.last_p4 = "p4: not tracked"
    return "   [%s]" % R.last_p4


# --------------------------------------------------------------------------- #
#  Property helpers - UE renames properties between 5.x versions
# --------------------------------------------------------------------------- #
def try_set(obj, value, *names):
    for n in names:
        try:
            obj.set_editor_property(n, value)
            return n
        except Exception:
            continue
    return None


# --------------------------------------------------------------------------- #
#  Textures
# --------------------------------------------------------------------------- #
def _import_tex(R, src, dest_dir, name, role, dry):
    path = dest_dir + "/" + name
    exists = eal.does_asset_exist(path)
    action = "replace" if exists else "create"
    if dry:
        R.log("    would %s %s" % (action, path))
        R.add(path, role, "would " + action)
        return None
    if not _checkout_if_needed(R, path):
        R.add(path, role, action, False, "read-only, checkout failed")
        return None
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", src)
    task.set_editor_property("destination_path", dest_dir)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    task.set_editor_property("factory", unreal.TextureFactory())
    tools.import_asset_tasks([task])
    tex = eal.load_asset(path)
    if not tex:
        R.log("  !! import failed: %s" % path)
        R.add(path, role, action, False, "import failed")
        return None
    for k, v in SETTINGS[role].items():
        tex.set_editor_property(k, v)
    tex.set_editor_property("mip_gen_settings",
                            unreal.TextureMipGenSettings.TMGS_FROM_TEXTURE_GROUP)
    tex.set_editor_property("never_stream", False)
    w, h = tex.blueprint_get_size_x(), tex.blueprint_get_size_y()
    if max(w, h) > MAX_TEXTURE_SIZE:
        R.warnings.append("%s is %dx%d - over the 4K limit" % (name, w, h))
    if not eal.save_asset(path, only_if_is_dirty=False):
        R.log("  !! SAVE FAILED %s" % path)
        R.add(path, role, action, False, "save failed - open elsewhere?")
        return None
    R.log("    %sd %-46s %sx%s%s" % (action, name, w, h, _p4_note(R, path)))
    R.add(path, role, action, note=R.last_p4)
    return tex


# --------------------------------------------------------------------------- #
#  Material instance
# --------------------------------------------------------------------------- #
def _parent_texture_params(R, parent):
    """The texture parameter names the parent material declares.

    Read off the PARENT, not the instance: a fresh MaterialInstanceConstant
    only lists the parameters it already overrides, so it reports nothing.
    """
    for fn in ("get_texture_parameter_names", "get_texture_parameters"):
        try:
            names = getattr(mel, fn)(parent)
            if names:
                return [str(n) for n in names]
        except Exception:
            continue
    return []


def _pick_param(available, role, override):
    if override:
        return override if (not available or override in available) else None
    want = TEX_PARAMS.get(role)
    if want and (not available or want in available):
        return want
    for n in available or []:
        low = n.lower()
        if any(k in low for k in KEYWORDS.get(role, ())):
            return n
    return None


def _set_tex_param(mi, name, tex, have):
    """Wire one texture. Returns the parameter name that took, or None."""
    if name and (not have or name in have):
        try:
            mel.set_material_instance_texture_parameter_value(mi, name, tex)
            return name
        except Exception:
            pass
    for cand in CANDIDATES.get(_role_key(name), ()):
        if have and cand not in have:
            continue
        try:
            mel.set_material_instance_texture_parameter_value(mi, cand, tex)
            return cand
        except Exception:
            continue
    return None


def _role_key(name):
    for k, v in TEX_PARAMS.items():
        if v == name:
            return k
    return "sro"


def _overrides(mi):
    """{parameter: texture} the instance really holds, or None if unreadable.

    The list on the asset, not get_material_instance_texture_parameter_value:
    that falls back to the parent's default, so a lost normal reads as
    T_Default_N. Nor the return of the setter, which is False even on success.
    """
    try:
        out = {}
        for v in mi.get_editor_property("texture_parameter_values"):
            info = v.get_editor_property("parameter_info")
            out[str(info.get_editor_property("name"))] = v.get_editor_property("parameter_value")
        return out
    except Exception:
        return None


def _lost(mi, wanted):
    """Which of {parameter: texture} did not make it onto the instance."""
    have = _overrides(mi)
    if have is None:
        return []
    return [p for p in wanted if have.get(p) is None]


def _current_parent(R, parent_path):
    """An old saved parent the TA deleted -> its replacement, once per run."""
    key = parent_path.split(".")[0]
    if key in OLD_MI_PARENTS and not eal.does_asset_exist(key):
        if not getattr(R, "_parent_moved", False):
            R.log("  MI parent %s no longer exists - using %s"
                  % (key.rsplit("/", 1)[-1], DEFAULT_MI_PARENT))
            R._parent_moved = True
        return DEFAULT_MI_PARENT
    return parent_path


def _make_mi(R, entry, textures, parent_path, dry, scalars=None,
             tex_params=None, mi_name=None, dest_dir=None):
    base = entry.get("base", "")
    name = mi_name or ("MI_" + (base[2:] if base.startswith("T_") else base))
    dest_dir = dest_dir or entry.get("dir", "")
    if not dest_dir:
        R.log("  !! no MI folder for %s" % name)
        R.add(name, "material", "skip", False, "no MI folder")
        return None
    path = dest_dir + "/" + name
    exists = eal.does_asset_exist(path)
    action = "replace" if exists else "create"
    parent_path = _current_parent(R, parent_path)
    if dry:
        parent = eal.load_asset(parent_path)
        note = "" if parent else "parent missing: %s" % parent_path
        R.log("    would %s %s on %s" % (action, path,
                                         parent_path.rsplit("/", 1)[-1]))
        R.add(path, "material", "would " + action, not bool(note), note)
        return None
    parent = eal.load_asset(parent_path)
    if not parent:
        R.log("  !! MI parent missing: %s" % parent_path)
        R.add(path, "material", action, False, "parent missing")
        return None
    have = _parent_texture_params(R, parent)
    if exists:
        if not _checkout_if_needed(R, path):
            R.add(path, "material", action, False, "read-only, checkout failed")
            return None
        mi = eal.load_asset(path)
    else:
        mi = tools.create_asset(name, dest_dir, unreal.MaterialInstanceConstant,
                                unreal.MaterialInstanceConstantFactoryNew())
    if mi is None:
        R.log("  !! could not create %s" % path)
        R.add(path, "material", action, False, "create_asset failed")
        return None
    try:
        mel.set_material_instance_parent(mi, parent)
    except Exception:
        try:
            mi.set_editor_property("parent", parent)
        except Exception as e:
            R.log("  !! could not set the parent (%s)" % e)
    wired, missing, wanted = [], [], {}
    for role, tex in textures.items():
        if tex is None:
            continue
        override = (tex_params or {}).get(role)
        pname = _pick_param(have, role, override)
        got = _set_tex_param(mi, pname, tex, have)
        if got:
            wanted[got] = (role, tex)
        (wired.append("%s->%s" % (ROLE_LABEL.get(role, role), got)) if got
         else missing.append(ROLE_LABEL.get(role, role)))
    set_vals = {}
    for k, v in (scalars or {}).items():
        try:
            mel.set_material_instance_scalar_parameter_value(mi, str(k), float(v))
            set_vals[k] = round(float(
                mel.get_material_instance_scalar_parameter_value(mi, str(k))), 4)
        except Exception:
            missing.append("scalar " + str(k))
    try:
        mel.update_material_instance(mi)
    except Exception:
        pass
    ok = eal.save_asset(path, only_if_is_dirty=False)
    # Check what was saved, not what was asked for. On 2026-10-30 an 8K import
    # logged "N->Normal Map" and saved an instance with no normal override, and
    # the same call on the same texture worked afterwards. Cause not found, so
    # verify, wire it again from a fresh load, and only then believe it.
    for _attempt in range(2):
        lost = _lost(mi, wanted)
        if not lost:
            break
        R.log("    %s lost %s - setting it again" % (name, ", ".join(lost)))
        for p in lost:
            fresh = eal.load_asset(wanted[p][1].get_path_name().split(".")[0])
            mel.set_material_instance_texture_parameter_value(mi, p, fresh or wanted[p][1])
        mel.update_material_instance(mi)
        ok = eal.save_asset(path, only_if_is_dirty=False)
    for p in _lost(mi, wanted):
        label = ROLE_LABEL.get(wanted[p][0], wanted[p][0])
        wired = [w for w in wired if not w.startswith(label + "->")]
        missing.append(label)
        R.warnings.append("%s has no %s map - the parent's default is showing, wire it by hand"
                          % (name, label))
    R.log("    %s %s  [%s]%s" % (("%sd" % action) if ok else "!! SAVE FAILED", path,
                                 ", ".join(wired) or "nothing wired",
                                 _p4_note(R, path) if ok else ""))
    R.add(path, "material", action, ok,
          ("not wired: %s" % ", ".join(missing)) if missing else
          (R.last_p4 if ok else "save failed"))
    if R.assets:
        R.assets[-1]["scalars"] = set_vals
    return mi


# --------------------------------------------------------------------------- #
#  Static mesh
# --------------------------------------------------------------------------- #
def _import_mesh(R, src, dest_dir, name, opts, dry):
    path = dest_dir + "/" + name
    exists = eal.does_asset_exist(path)
    action = "replace" if exists else "create"
    if dry:
        R.log("    would %s %s   <- %s" % (action, path, os.path.basename(src)))
        R.add(path, "mesh", "would " + action)
        return None
    if not _checkout_if_needed(R, path):
        R.add(path, "mesh", action, False, "read-only, checkout failed")
        return None

    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("import_materials", False)
    ui.set_editor_property("import_as_skeletal", False)
    ui.set_editor_property("mesh_type_to_import",
                           unreal.FBXImportType.FBXIT_STATIC_MESH)
    smd = ui.get_editor_property("static_mesh_import_data")
    if smd is not None:
        try_set(smd, bool(opts.get("combine_meshes", True)), "combine_meshes")
        try_set(smd, float(opts.get("import_scale", 1.0)), "import_uniform_scale")
        try_set(smd, bool(opts.get("generate_lightmap_uvs", False)),
                "generate_lightmap_u_vs", "generate_lightmap_uvs")
        try_set(smd, bool(opts.get("auto_collision", False)), "auto_generate_collision")
        try_set(smd, bool(opts.get("nanite", True)), "build_nanite")
        rot = opts.get("rotation")
        if rot:
            # (roll, pitch, yaw): OBJ carries no axis, and UE lays a Y-up one
            # on its back - roll +90 stands it up. Measured, see mesh_formats.
            try_set(smd, unreal.Rotator(*[float(x) for x in rot]), "import_rotation")
        ui.set_editor_property("static_mesh_import_data", smd)

    task = unreal.AssetImportTask()
    task.set_editor_property("filename", src)
    task.set_editor_property("destination_path", dest_dir)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    task.set_editor_property("options", ui)
    tools.import_asset_tasks([task])
    _drop_extras(R, task, path)
    mesh = eal.load_asset(path)
    if not mesh:
        R.log("  !! mesh import failed: %s" % path)
        R.add(path, "mesh", action, False, "import failed")
        return None

    tris = _triangles(mesh)
    slots = _slots(mesh)
    if tris and tris > MAX_TRIANGLES:
        R.warnings.append("%s has %d triangles - over the %d cap"
                          % (name, tris, MAX_TRIANGLES))
    if slots > MAX_MATERIALS:
        R.warnings.append("%s has %d material slots - over the cap of %d"
                          % (name, slots, MAX_MATERIALS))
    if opts.get("nanite", True):
        _ensure_nanite(R, mesh, name)
    R.log("    %sd %-46s tris=%s slots=%d" % (action, name, tris or "?", slots))
    return mesh


def _drop_extras(R, task, mesh_path):
    """Interchange's OBJ import makes materials and textures even when told not
    to. They exist only in memory at this point - never saved - so delete them
    before anything can refer to them or save them."""
    for p in [str(x) for x in task.get_editor_property("imported_object_paths")]:
        pkg = p.split(".")[0]
        if pkg == mesh_path:
            continue
        try:
            obj = unreal.load_asset(pkg)
            if isinstance(obj, (unreal.MaterialInterface, unreal.Texture)):
                if os.path.isfile(_asset_file(pkg)):
                    continue                 # on disk: an existing asset, never delete
                eal.delete_asset(pkg)
                R.log("    removed %s (made by the importer, not wanted)" % pkg.rsplit("/", 1)[-1])
        except Exception:
            pass


def _triangles(mesh):
    """The source triangle count. get_num_triangles() is no use on a Nanite
    mesh: it reports the fallback, 8,574 for a mesh of 1,557,225."""
    try:
        return int(mesh.get_static_mesh_description(0).get_triangle_count())
    except Exception:
        pass
    try:
        return int(mesh.get_num_triangles(0))
    except Exception:
        return 0


def _slots(mesh):
    try:
        return len(mesh.get_editor_property("static_materials") or [])
    except Exception:
        return 0


def _nanite_on(mesh):
    try:
        st = mesh.get_editor_property("nanite_settings")
        return bool(st.get_editor_property("enabled"))
    except Exception:
        pass
    for prop in ("is_nanite_enabled", "nanite_enabled"):
        try:
            return bool(mesh.get_editor_property(prop))
        except Exception:
            continue
    return None


def _ensure_nanite(R, mesh, name):
    """Nanite on, then rebuild - the flag alone does not build the mesh data."""
    if _nanite_on(mesh):
        return True
    sub = None
    try:
        sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    except Exception:
        sub = None
    settings = unreal.MeshNaniteSettings()
    settings.set_editor_property("enabled", True)
    done = False
    if sub is not None:
        for args in ((mesh, settings, True), (mesh, settings)):
            try:
                sub.set_nanite_settings(*args)
                done = True
                break
            except Exception:
                continue
    else:
        try:
            mesh.set_editor_property("nanite_settings", settings)
            done = True
        except Exception as e:
            R.log("    (could not set nanite_settings: %s)" % e)
            return False
    if not done:
        R.log("    (no way to set Nanite here - do it by hand on %s)" % name)
        return False
    if sub is not None:
        try:
            sub.build_nanite(mesh)
        except Exception:
            try:
                unreal.EditorStaticMeshLibrary.build_nanite(mesh)
            except Exception:
                pass
    return True


def _assign(R, mesh, mis, path, dry):
    """Put the instances on the mesh's slots. `mis` is
    [(instance, slot name, position among the mesh's texture sets)].

    A set that knows its slot (a glTF material) goes on that slot by name:
    Unreal doesn't promise to keep the file's material order. Otherwise a set
    goes by its position in the table, so unticking the first set can't slide
    the second onto its slot. With several named sets a slot that
    can't be found stays empty and is reported - a wrong material is harder to
    notice than a missing one.
    """
    if mesh is None or not mis or dry:
        if dry and mis:
            R.log("    would assign %d instance(s) to %s" % (len(mis), path))
        return
    try:
        mats = list(mesh.get_editor_property("static_materials") or [])
    except Exception as e:
        R.log("    !! could not read material slots (%s)" % e)
        return
    if not mats:
        R.log("    !! %s has no material slot - wire it by hand" % path)
        return
    by_name = {}
    for i, sm in enumerate(mats):
        try:
            by_name[str(sm.get_editor_property("material_slot_name")).lower()] = i
        except Exception:
            pass
    done = 0
    for mi, slot, index in mis:
        target = index
        if slot:
            target = by_name.get(slot.lower())
            if target is None and len(mis) == 1:
                target = 0                      # only one thing it can mean
            elif target is None:
                msg = "%s: no material slot named %s - left unassigned" % (path, slot)
                R.log("    !! " + msg)
                R.warnings.append(msg)
                continue
        if target >= len(mats):
            msg = "%s: more texture sets (%d) than material slots (%d)" % (
                path, len(mis), len(mats))
            R.log("    !! " + msg)
            R.warnings.append(msg)
            break
        try:
            mats[target].set_editor_property("material_interface", mi)
            done += 1
        except Exception as e:
            R.log("    !! slot %d not set (%s)" % (target, e))
    try:
        mesh.set_editor_property("static_materials", mats)
    except Exception as e:
        R.log("    !! slots not applied (%s)" % e)
        return
    R.log("    assigned %d instance(s) to %s" % (done, path))


# --------------------------------------------------------------------------- #
#  Run
# --------------------------------------------------------------------------- #
def _allowed(path, roots):
    p = (path or "").rstrip("/")
    # /Temp: in memory only, never saved - what the live tests write to.
    return p.startswith(("/Game/", "/Temp/")) and any(
        p == r.rstrip("/") or p.startswith(r) for r in roots)


def run(manifest, mi_root="", mi_parent=DEFAULT_MI_PARENT, mi_scalars=None,
        tex_params=None, nanite=True, combine_meshes=True, auto_collision=False,
        generate_lightmap_uvs=False, import_scale=1.0, assign_materials=True,
        make_mi=True, dry_run=True, add_to_p4=False, result_file=None,
        quiet=False, sync_browser=False, allowed_roots=None):
    """Import everything in `manifest` (a path to the JSON mesh_import wrote)."""
    t0 = time.time()
    R = _Run(quiet)
    R.add_to_p4 = add_to_p4
    roots = tuple(allowed_roots or ALLOWED_ROOTS)
    out = dict(ok=True, dry_run=dry_run, tool=TOOL, version=VERSION,
               sets=[], assets=[], lines=[], warnings=[], unexpected_add=[],
               seconds=0.0)

    def finish(summary, ok=None):
        summary["assets"] = R.assets
        summary["lines"] = R.lines
        summary["warnings"] = R.warnings
        summary["unexpected_add"] = R.unexpected_add
        summary["seconds"] = round(time.time() - t0, 1)
        if ok is not None:
            summary["ok"] = ok and R.errors == 0
        if result_file:
            try:
                with open(result_file, "w", encoding="utf-8") as f:
                    json.dump(summary, f, indent=2)
            except Exception as e:
                R.log("!! could not write the result file: %s" % e)
        return summary

    try:
        with open(manifest, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        R.log("!! manifest unreadable: %s" % e)
        out["error"] = str(e)
        return finish(out, False)

    sets = data.get("sets") or []
    R.log("%s %s - %d set(s) - %s" % (TOOL, VERSION, len(sets),
                                      "DRY RUN" if dry_run else "WRITE"))
    if not sets:
        R.log("nothing to do")
        return finish(out, True)
    if make_mi and mi_parent and not _allowed(mi_root, tuple(allowed_roots or MI_ALLOWED_ROOTS)):
        R.log("!! MI folder must be under %s" % " or ".join(MI_ALLOWED_ROOTS))
        out["error"] = "MI folder not allowed: %s" % mi_root
        return finish(out, False)

    opts = dict(nanite=nanite, combine_meshes=combine_meshes,
                auto_collision=auto_collision,
                generate_lightmap_uvs=generate_lightmap_uvs,
                import_scale=import_scale)
    scalars = mi_scalars or {}

    try:
        with _AutoAdd(R, add_to_p4 or dry_run):
            for entry in sets:
                mesh_name = entry.get("mesh", "")
                mesh_dir = (entry.get("mesh_dir") or "").rstrip("/")
                R.log("")
                R.log("[%s] %s" % (entry.get("key", "?"), mesh_name or "(no mesh)"))
                if mesh_name and not mesh_name.startswith("SM_"):
                    R.warnings.append("%s does not start with SM_" % mesh_name)
                if mesh_dir and not _allowed(mesh_dir, roots):
                    R.log("  !! mesh folder not allowed: %s" % mesh_dir)
                    R.add(mesh_dir, "mesh", "skip", False, "folder not allowed")
                    continue

                # ---- textures and their instances, in listing order ---- #
                mis = []
                for tex in entry.get("textures") or []:
                    base = tex.get("base", "")
                    tdir = (tex.get("dir") or "").rstrip("/")
                    if not tdir or not _allowed(tdir, roots):
                        R.log("  !! texture folder not allowed: %s" % tdir)
                        continue
                    loaded = {}
                    for role, src in (tex.get("files") or {}).items():
                        if role not in SETTINGS or not src:
                            continue
                        if not os.path.isfile(src):
                            R.log("  !! missing file %s" % src)
                            R.add(tdir + "/" + base, role, "skip", False, "file missing")
                            continue
                        nm = os.path.splitext(os.path.basename(src))[0] or (
                            base + ROLE_LABEL.get(role, role))
                        tex_asset = _import_tex(R, src, tdir, nm, role, dry_run)
                        if tex_asset is not None and role in TEX_PARAMS:
                            loaded[role] = tex_asset
                    if not make_mi or not mi_parent:
                        continue
                    mi_dir = ""
                    mi_name = slot_name = ""
                    index = len(mis)
                    for m in entry.get("mi") or []:
                        if m.get("key") == tex.get("key"):
                            mi_dir = (m.get("dir") or "").rstrip("/")
                            mi_name = m.get("name") or ""
                            slot_name = m.get("slot") or ""
                            index = m.get("index", index)
                            break
                    mi_dir = mi_dir or mi_root.rstrip("/")
                    mi_name = mi_name or ("MI_" + (base[2:] if base.startswith("T_") else base))
                    mi = _make_mi(R, {"base": base}, loaded, mi_parent, dry_run,
                                  scalars=scalars, tex_params=tex_params,
                                  mi_name=mi_name, dest_dir=mi_dir)
                    if mi is not None:
                        mis.append((mi, slot_name, index))

                # ---- the mesh ---- #
                mesh = None
                fbx = entry.get("fbx", "")
                if mesh_name and mesh_dir:
                    if not os.path.isfile(fbx):
                        R.log("  !! FBX missing: %s" % fbx)
                        R.add(mesh_dir + "/" + mesh_name, "mesh", "skip", False,
                              "fbx missing")
                    else:
                        mesh = _import_mesh(R, fbx, mesh_dir, mesh_name,
                                            dict(opts, rotation=entry.get("rotation")), dry_run)
                        if mesh is not None and assign_materials:
                            _assign(R, mesh, mis, mesh_dir + "/" + mesh_name, dry_run)
                        if mesh is not None and not dry_run:
                            p = mesh_dir + "/" + mesh_name
                            ok = eal.save_asset(p, only_if_is_dirty=False)
                            R.log("    %s %s%s" % ("saved" if ok else "!! SAVE FAILED",
                                                   p, _p4_note(R, p) if ok else ""))
                            R.add(p, "mesh", "saved" if ok else "save", ok,
                                  R.last_p4 if ok else "save failed")
                names = []
                for m in mis:
                    try:
                        names.append(m[0].get_name())
                    except Exception:
                        names.append("")
                out["sets"].append({"mesh": mesh_name, "mesh_dir": mesh_dir,
                                    "mi": names})

            if sync_browser and not dry_run:
                try:
                    unreal.EditorAssetLibrary.sync_browser_to_assets(
                        [a["path"] for a in R.assets if a.get("ok")])
                except Exception:
                    pass
    except Exception as e:
        R.log("!! %s" % e)
        out["error"] = str(e)
        return finish(out, False)

    R.log("")
    R.log("done - %d asset(s), %d error(s)" % (len(R.assets), R.errors))
    if R.unexpected_add:
        R.log("!! the editor marked %d file(s) for add anyway - they are listed "
              "in unexpected_add" % len(R.unexpected_add))
    return finish(out, True)


def main():
    run(manifest=CONFIG.get("manifest", ""), **{
        k: v for k, v in CONFIG.items() if k != "manifest"})


if __name__ == "__main__":
    main()
