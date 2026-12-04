# Lighting BP Reference & Cookbook (ProjectOG / IMMO_Client)

Distilled from Hong's `Lighting_BP_Handoff.md` (2026-10-20 → 2026-12-03).

## 1. Canonical Control Set

Defaults should be read from the source light/bulb MI rather than invented. Category is `"Light"` for new BPs (or match the existing category when duplicating an existing BP). All variables must have `instance_editable = True`.

| Variable | Type (`EdGraphPinType`) | Default Rule | Drives | Fully-Qualified Function / Value Pin |
|---|---|---|---|---|
| `LightOff` | `(PinCategory="bool")` | `false` | TRUE-only branch: hide light(s) + bulb off | `K2Node_IfThenElse` → `then` only (`else` EMPTY) |
| `LightColor` | `(PinCategory="struct",PinSubCategoryObject="/Script/CoreUObject.LinearColor")` | bulb `Emissive Color` or white | light color (+ DMI `Emissive Color` if approved) | `/Script/Engine.LightComponent:SetLightColor` → `NewLightColor`, `bSRGB="true"` |
| `LightIntensity` | `(PinCategory="real",PinSubCategory="float")` | source `intensity` (or `150.0` Lumens) | `intensity` | `/Script/Engine.LightComponent:SetIntensity` → `NewIntensity` |
| `AttenuationRadius` | `(PinCategory="real",PinSubCategory="float")` | source `attenuation_radius` (or `350.0`) | `attenuation_radius` | `/Script/Engine.LocalLightComponent:SetAttenuationRadius` → `NewRadius` |
| `SourceRadius` | `(PinCategory="real",PinSubCategory="float")` | source `source_radius` (or `2.5`) | `source_radius` | `/Script/Engine.PointLightComponent:SetSourceRadius` → `bNewValue` |
| `InnerConeAngle` *(SpotLight)* | `(PinCategory="real",PinSubCategory="float")` | source `inner_cone_angle` (or `15.0`) | `inner_cone_angle` | `/Script/Engine.SpotLightComponent:SetInnerConeAngle` → `NewInnerConeAngle` |
| `OuterConeAngle` *(SpotLight)* | `(PinCategory="real",PinSubCategory="float")` | source `outer_cone_angle` (or `50.0`) | `outer_cone_angle` | `/Script/Engine.SpotLightComponent:SetOuterConeAngle` → `NewOuterConeAngle` |
| `VolumetricFogAmount` | `(PinCategory="real",PinSubCategory="float")` | source `volumetric_scattering_intensity` (or `1.0`) | `volumetric_scattering_intensity` | `/Script/Engine.LightComponent:SetVolumetricScatteringIntensity` → `NewIntensity` |

Never duplicate a control an existing BP already exposes.

## 2. Render-Verified Off Material Cheat Sheet

| Master / Parent | Working Off Parameter | Known Trap (DO NOT USE) |
|---|---|---|
| `LDtemp_MI_EmissiveMaster` | `EmissiveMultiplier = 0` (off texture `E_LCDOff`) | — |
| `M_EV_Scene_Emissive` | `EmissiveBrightness = 0` (or black `EmissiveColor`) | `TurnOffLight = 1` still renders lit |
| `M_Emissive_Lit_Simple` / `MT_Emissive_Lit` | `EmissiveSwitch = 0` | `EmissiveIntensity = 0` still glows (it is a lerp alpha) |

Existing shared off MIs under `/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/MI/`:
- `MI_Props_KWC_BulbEmissive_Off` (child of `MI_Props_KWC_BulbEmissive`, `EmissiveSwitch = 0`)
- `MI_Lamp_Modern_WallFixture_Emissive_Off`
- `MI_Prop_Signboard_Light_12_Off`
- `MI_SampleScene_Prop_Signboard_Light03_14_Off`

### Creating a new child Off MIC (when not using DMI)
```python
MEL = unreal.MaterialEditingLibrary
off = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
    NAME,
    "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/MI",
    unreal.MaterialInstanceConstant,
    unreal.MaterialInstanceConstantFactoryNew(),
)
MEL.set_material_instance_parent(off, on_mi)
MEL.set_material_instance_scalar_parameter_value(off, "EmissiveSwitch", 0.0)
MEL.update_material_instance(off)
unreal.EditorAssetLibrary.save_asset(OFF_PATH, False)
```
Never edit the shared ON MI directly.

## 3. IGMaestroGraphAPI & UE Python Pitfalls

- Functions in `create_function_call_node` must be **fully qualified** (e.g. `/Script/Engine.SceneComponent:SetVisibility`, `/Script/Engine.PrimitiveComponent:SetMaterial`, `/Script/Engine.PrimitiveComponent:CreateDynamicMaterialInstance`, `/Script/Engine.MaterialInstanceDynamic:SetScalarParameterValue`, `/Script/Engine.MaterialInstanceDynamic:SetVectorParameterValue`).
- `add_member_variable` requires an `EdGraphPinType` built with `.import_text(...)`.
- Defaults must be set on the CDO via `IGMaestroGraphAPI.set_class_default_value(bp, name, "text")` after compiling.
- New variables on already-placed instances read `0`, not the CDO default — never rely on a default-true `LightOn` variable.
- `unreal.Rotator` positional constructor is `(roll, pitch, yaw)` — always use keyword arguments `unreal.Rotator(pitch=..., yaw=..., roll=...)`.
- `EditorLoadingAndSavingUtils.reload_packages([pkg], unreal.ReloadPackagesInteractionMode.ASSUME_POSITIVE)` requires Package objects (not strings) and the enum (not `True`).
- `RenderingLibrary.read_render_target_raw_uv` returns `Color` values already on a `0..255` scale (do not multiply by 255).
- Setting a transform on an SCS component of a placed actor re-runs the construction script and invalidates handles — re-fetch the component before each property set.
- Re-basing a light under a new parent: compute `new_rel = want_world * parent_world_transform.inverse()`.
- Never pass `SCS_BASE_COLOR` to SceneCapture2D on `L_HK_Map` (crash C7) — always use `SCS_FINAL_COLOR_LDR`.
- If emissive clips to white in SceneCapture2D, temporarily set `MPC_Global` (`/Game/OG2/IMMOArts/Materials/04_Utility/MPC_Global`) scalar `Emissive_Global` to `0.003` and restore its original value in `finally`.

## 4. Reference Lighting BPs in Project

- `BP_Lamp_KWC_Hanging_A_ParaExposed` — 3-mesh hanging assembly (Cord + Shade + Bulb), Slot 1 overridden to `MI_Props_KWC_BulbEmissive`, Stationary SpotLight at Z=-70.5, approved DMI + TRUE-only `LightOff`.
- `BP_Lamp_KWC_Canned_A_ParaExposed` — Single scaled mesh (`scale` on component, actor scale 1), 8 controls, approved DMI, Stationary SpotLight.
- `BP_Lamp_KWC_Light_02_ParaExposed` — Merged mesh + 2 spots into one BP.
- `BP_Ceiling_Lamp_ParaExposed` — Duplicate-first workflow, existing DMI reuse, chained off `ForEachLoop.Completed`.
- `BP_SampleScene_Prop_TableLamp_K4000_low_ParaExposed` — Off-MIC + TRUE-only `LightOff`, preserving pre-existing controls.

## 5. Placed Actor Replacement Checklist (When Requested)

1. Assert expected world name and record pre-existing dirty maps.
2. Check for `__ExternalActors__` / `__ExternalObjects__` Level Instance overrides first.
3. Back up every external actor `.uasset` to a backup folder and checkout via SourceControl/P4.
4. Record each actor's location, rotation, `runtime_grid`, `folder_path`, label, and mesh world transform.
5. Spawn the BP at the pivot actor's location/rotation (actor scale `1.0`), preserve label prefix, `runtime_grid`, and `folder_path`, then `destroy_actor` the old actors and save the level.
6. Reload from disk and verify `0.0` world-transform diff, `0` old actors remaining, and exact P4 `add`/`delete` actions.
