---
name: og-lighting-bp
description: Create or extend parameterized "ParaExposed" lighting Blueprints in UE5 ProjectOG / IMMO_Client from placed/pasted StaticMeshActors or existing lamp BPs. Covers probing mesh bounds/material slots/nearby lights, building SCS components and instance-editable Light variables, wiring IGMaestroGraphAPI construction scripts with the mandatory TRUE-only LightOff branch (Off-MIC or approved DMI), SCS_FINAL_COLOR_LDR SceneCapture pixel verification, disk-reload checks, optional placed-actor replacement, and numbered Perforce CL packaging. Use whenever Hong asks to turn meshes/actors into a lighting BP, make a ParaExposed lamp BP, expose light parameters on a fixture, or add LightOff/emissive controls to a lamp.
---

# OG Lighting BP (`ParaExposed` Builder & Verifier)

Creates and verifies parameterized Unreal Engine 5.8 lighting Blueprints for **ProjectOG / IMMO_Client** following the studio's proven `ParaExposed` conventions.

## Paths & Bridge

- **Lighting BP folder**: `/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/BP/`
- **Off-material folder**: `/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/MI/`
- **Naming**:
  - Brand-new BP: `BP_Lamp_<Area>_<Fixture>_ParaExposed` (e.g. `BP_Lamp_KWC_Hanging_A_ParaExposed`)
  - Duplicated BP: `<OriginalName>_ParaExposed`
- **Execution**: Run all `scripts/ue/*.py` modules via `og-texture-pipeline/scripts/ue_run.py` using the `python.toolbuild` interpreter and `uproject` from `.agents/state/machine.local.json`:
  ```powershell
  & "<toolbuild_python>" ".agents/skills/og-texture-pipeline/scripts/ue_run.py" `
    ".agents/skills/og-lighting-bp/scripts/ue/<module>.py" '<json params>' `
    --uproject "<uproject>" --timeout 180
  ```

## Non-Negotiable Rules

Read [references/handoff-spec.md](./references/handoff-spec.md) and `.agents/skills/og-texture-pipeline/references/ue-crash-log.md` before modifying any Blueprint or writing new in-editor code.

1. **TRUE-only `LightOff` branch**: Add `LightOff` (`bool`, instance-editable, default `false`). Wire `K2Node_IfThenElse` **TRUE (`then`) branch ONLY** (hide light(s) + turn bulb emissive off). Leave the **FALSE (`else`) branch strictly EMPTY** (0 connections). Never default-true `LightOn` with a `SetMaterial` on the "on" branch.
2. **Off-MIC by default; DMI only when approved**: Default off implementation is a child `MaterialInstanceConstant` of the bulb's ON MI overriding only the verified emissive-off scalar (`EmissiveSwitch=0` for `M_Emissive_Lit_Simple`, `EmissiveBrightness=0` for `M_EV_Scene_Emissive`). Only use a `MaterialInstanceDynamic` (`LightColor` driving `Emissive Color` + `EmissiveSwitch=0`) when Hong explicitly approves it.
3. **Mandatory render pixel verification**: Always verify ON vs OFF (and color separation for DMI) with a `SceneCapture2D` using **`SCS_FINAL_COLOR_LDR`** (never `SCS_BASE_COLOR` — crash C7), all scene lighting show flags OFF, manual exposure, and measured 0–255 pixel luminance. Never trust a parameter name without rendering.
4. **Add ONLY what was asked**: Do not refactor, rename, or touch unrelated nodes/variables/defaults on existing BPs.
5. **Confirm 3 choices up front** (never assume):
   - Bulb emissive & `LightColor`: approved DMI vs Off-MIC vs no bulb override.
   - Light component type, mobility, and shadows (SpotLight vs PointLight; Stationary 4-overlap cap vs Movable no-shadows).
   - Replacement scope: create BP only vs replace specific pasted/LI actors.
6. **Perforce & map safety**: Never switch World Partition maps; record pre-existing dirty packages; never `p4 submit`; move newly created/edited depot files out of `default` into a dedicated numbered pending CL (`[IMMO][Lighting] ...`) — or `p4 revert -k <exact-disk-path>` only on the specific file if Hong wants it kept local.
7. **Unreal Python `Rotator` gotcha**: Always pass keyword arguments `unreal.Rotator(pitch=..., yaw=..., roll=...)` — positional order in UE Python is `(roll, pitch, yaw)`.

## Standard Workflow

### Step 1 — Probe (Read-Only)

If the user pasted Unreal `Begin Map ... End Map` actor text, extract each actor's `StaticMesh`, `RelativeLocation`, `RelativeRotation`, `RelativeScale3D`, and `Name`. Compute local component offsets relative to the chosen pivot actor (typically the top/mounting mesh at `(0, 0, 0)`).

Run `scripts/ue/probe_lamp.py` to inspect:
- Open world + pre-existing dirty map/content packages
- Each mesh's bounding box, material slots, parent chains, and **per-slot triangle Z/radius geometry** (distinguishes glass globe vs metal socket when slot names are generic like `ZenUV_Generic_Material`)
- Existing BPs/MIs in `Common/Lighting/` and nearby light actors (for reading real defaults)

```json
{
  "meshes": [
    "/Game/OG2/IMMOArts/Environments/Props/KWC/Mesh/Lights/SM_Light_Hanging_Chord_A_Half",
    "/Game/OG2/IMMOArts/Environments/Props/KWC/Mesh/Lights/SM_Light_Hanging_A_PlasticShade",
    "/Game/OG2/IMMOArts/Environments/Props/KWC/Mesh/Lights/SM_Light_Hanging_A_Bulb"
  ],
  "target_location": [18228.202, -196228.13, 2657.472],
  "inspect_slots_for": [
    "/Game/OG2/IMMOArts/Environments/Props/KWC/Mesh/Lights/SM_Light_Hanging_A_Bulb"
  ]
}
```

### Step 2 — Confirm Decisions With Hong

Before creating any asset, confirm:
1. Bulb emissive material / slot + Off-MIC vs DMI
2. Light type (`SpotLight` / `PointLight`), mobility (`Stationary` / `Movable`), shadows, and light Z placement (place just outside/below bulb glass & shade rim if casting shadows)
3. Create BP only vs replace placed actors in a specific Level Instance

### Step 3 — Build the BP

For a brand-new BP from 1+ meshes, run `scripts/ue/build_para_lamp_bp.py` with a JSON spec:

```json
{
  "bp_name": "BP_Lamp_KWC_Hanging_A_ParaExposed",
  "bp_dir": "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/BP",
  "category": "Light",
  "components": [
    {"name": "SM_Light_Hanging_Chord_A_Half", "mesh": "/Game/.../SM_Light_Hanging_Chord_A_Half", "loc": [0, 0, 0]},
    {"name": "SM_Light_Hanging_A_PlasticShade", "mesh": "/Game/.../SM_Light_Hanging_A_PlasticShade", "loc": [0, 0, -49.301907]},
    {"name": "SM_Light_Hanging_A_Bulb", "mesh": "/Game/.../SM_Light_Hanging_A_Bulb", "loc": [0, 0, -58.296426], "material_overrides": {"1": "/Game/OG2/IMMOArts/Environments/Props/KWC/MI/MI_Props_KWC_BulbEmissive"}}
  ],
  "light": {
    "type": "SpotLight",
    "name": "SpotLight",
    "loc": [0, 0, -70.5],
    "rot": [-90.0, 0.0, 0.0],
    "mobility": "Stationary",
    "units": "Lumens",
    "cast_shadows": true
  },
  "defaults": {
    "LightIntensity": 150.0,
    "AttenuationRadius": 350.0,
    "SourceRadius": 2.5,
    "InnerConeAngle": 15.0,
    "OuterConeAngle": 50.0,
    "VolumetricFogAmount": 1.0
  },
  "bulb": {
    "mode": "dmi",
    "component": "SM_Light_Hanging_A_Bulb",
    "slot": 1,
    "on_mi": "/Game/OG2/IMMOArts/Environments/Props/KWC/MI/MI_Props_KWC_BulbEmissive",
    "color_param": "Emissive Color",
    "off_param": "EmissiveSwitch",
    "off_value": 0.0
  }
}
```

- For `bulb.mode = "off_mic"`, provide `"off_mi": "/Game/.../MI_*_Off"` (create it first as a child of `on_mi` if it doesn't exist).
- For duplicating/extending an existing BP (Workflow A), back up the `.uasset`, duplicate via `EditorAssetLibrary.duplicate_asset`, snapshot any placed instances, and wire onto a safe exec tail (see [references/handoff-spec.md](./references/handoff-spec.md)).

### Step 4 — Verify Everything (Mandatory)

Run `scripts/ue/verify_para_lamp_bp.py` to confirm all 6 checks in one call:
1. **Compile 0 errors / 0 warnings** and `validate_blueprint == OK`
2. **Reload from disk** (`ReloadPackagesInteractionMode.ASSUME_POSITIVE`)
3. **Transform alignment**: `0.000 cm` / `0.000 rad` / `0.0` scale diff against expected/live transforms
4. **Control read-back**: every exposed variable updates the light component + `LightOff` toggles `True -> False -> True`
5. **Render pixel verification**: `SCS_FINAL_COLOR_LDR` SceneCapture2D looking at the bulb glass — normal `Emissive_Global` (ON ~249–255 vs OFF ~0–10) + attenuated `Emissive_Global = 0.003` (warm/red/blue/green clearly separated, restored in `finally`), plus visually inspect exported PNGs with `read_file`
6. **Cleanliness**: `0` leftover temp actors, `0` new dirty content/map packages

### Step 5 — Perforce & Report

- Check `p4 -p <port> -u <user> -c <client> -ztag -F "%depotFile%|%action%|%change%" opened`.
- Move ONLY the new/edited BP (and any new off-MIC / replaced external actors) out of `default` into a new numbered pending CL (`[IMMO][Lighting] ...`); never touch Hong's unrelated open files and never run `p4 submit`.
- Report using the 4-part summary: (1) What was built, (2) What was verified (with exact numbers), (3) What needs Hong's check (e.g. Stationary Light Overlap viewport view, visual look), (4) Perforce CL number and exact affected files.
