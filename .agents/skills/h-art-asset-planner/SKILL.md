---
name: h-art-asset-planner
description: Plans game art assets from screenshots or briefs, produces bilingual structured HTML and Excel asset lists, applies canonical UE-style asset naming, runs self-audits, and guides gated concept phases. Use when planning game art assets, naming assets, generating asset lists, building art sheets, or working through concept approval phases.
---

# H_ArtAssetPlanner

Use when the user wants to plan game art assets from screenshots or briefs, produce structured lists (HTML sheet, Excel), run self-audits, and work through gated concept phases with explicit STOP points for approval.

## Miro-style board (primary UX)

A local drawing-board UI shows each workflow step as a card with an AI window (prewritten instruction, user adjustments, copy-to-clipboard).

| Step | Action |
|------|--------|
| Open | Run `scripts/open_miro_board.ps1` or open `board/index.html` |
| Optional HTTP | `scripts/serve_miro_board.ps1` (port 8765) if you want localhost instead of `file://` |
| After editing `board/data/default_project.json` | Run `scripts/rebuild_embed.ps1` so offline open still loads defaults |
| Handoff / backup | Use **Export JSON** in the UI; save `*_board_state.json` next to your assets |

More detail: `board/README.md`, `refs/miro_board_workflow.md`.

**Agent rule:** Point the user at the board for the active step. They paste **Copy full prompt** into chat; you must follow **Your adjustments** literally.

## Locks (do not violate unless user asks)

- Do not change game perspective or camera unless the user explicitly asks.
- Do not change art style unless the user explicitly asks.

## Phases (aligns with board lanes)

1. Brief and locks: genre, platform, reference summary; lock style and camera in writing.
2. Lists and audit: optional alt concept (single pitch, STOP); full category asset lists (STOP); self-audit table.
3. Concept art (gated): choose the concept workflow that fits the asset type. Use master sheets for broad style exploration; use individual asset generation for modular kits that need piece-level QA. For modular kits, generate individual candidates first, audit each piece, reject only failing pieces, then compose category sheets from approved pieces (STOP each).
4. Export: Kubee-style xlsx **and** HTML visual sheet (object-fit contain) with the xlsx embedded inside the HTML so the deliverable is self-contained (no external file dependency). The HTML sheet must render the xlsx rows as an inline data table (small per-row thumbnails, grouped by category, sortable headers optional) and offer a "Download .xlsx" button whose `href` is a base64 data URI of the xlsx binary. **Do not generate CSV** — the per-piece asset list lives directly in the xlsx fill script (or a sibling JSON), not as a separate CSV file.

## Asset list naming convention

When producing asset planner rows, follow the local `asset-sort` convention. If the `asset-sort` skill is available, read it for the latest canonical rules before finalizing names.

### Required planner columns

Every HTML/XLSX asset table must include:

- `ID`
- `Category`
- `English Listing`
- `中文列表`
- `Canonical Asset Filename`
- `Physical Size`
- `Priority`
- `Output Spec`
- `Production Notes`

Use Chinese only as display metadata in `中文列表`. **Never put Chinese characters in actual filenames.**

### Filename format

Art/media asset filenames use:

```text
{PREFIX}_{PascalDescription}_{Variant}{_Suffix}.{ext}
```

Rules:

- Prefixes are uppercase: `SM_`, `SK_`, `T_`, `M_`, `SH_`, `SFX_`, `BGM_`, `VOX_`, `FX_`, `UI_`, `SCN_`, `A_`, `FNT_`.
- Descriptions are English PascalCase, with underscore only between major semantic segments when useful: `SM_BuildingMediumCottage_01.glb`, `T_RockCliff_L_01_BC.png`.
- Variant numbers are two-digit zero-padded: `_01`, `_02`, `_13`.
- Texture suffixes are uppercase and come before the extension: `_BC`, `_N`, `_MRA`, `_E`, `_M`, `_O`, `_AO`, `_H`, `_R`, `_MT`.
- Do not encode priority in filenames; keep `P0`, `P1`, `P2`, `P3` as table metadata only.
- Do not use spaces, hyphens, lowercase slugs, or Chinese characters in canonical filenames.

### Common prefixes for art planning

- `SM_`: static mesh, e.g. `SM_PropBench_01.glb`
- `SK_`: skeletal mesh, e.g. `SK_Player_Male.glb`
- `T_`: texture/reference image, e.g. `T_BuildingMediumCottage_01_BC.png`
- `M_`: material resource, e.g. `M_BuildingPlaster.tres`
- `FX_`: particle/VFX scene or VFX texture, e.g. `FX_WaterSplash.tscn`
- `UI_`: UI texture/icon, e.g. `UI_Icon_Apple.png`
- `SCN_`: reusable prefab/packed scene, e.g. `SCN_DockModule_01.tscn`

Master artworks and mood references stay in planner/reference folders and are **not** asset rows unless the user explicitly asks to ship them as runtime textures.

### Naming examples

```text
SM_RockCliff_L_01.glb
SM_RockScatter_XS_08.glb
SM_PropBoatRow_02.glb
SM_TreeLargeBroadleaf_03.glb
SM_BuildingMediumCottage_04.glb
T_RockCliff_L_01_BC.png
T_TreeLargeBroadleaf_03_N.png
M_BuildingPlaster.tres
```

## Image generation

### Tool selection matrix (pick by job, not by default)

Every image MCP "redraws" rather than "restyles." Pick the tool whose strengths match the task. The strongest tool for **master concepts that must preserve a reference layout while applying a specific style** is usually `image-azure` (gpt-image-2) — its long-prompt structural adherence beats every available image-to-image flow.

| Task | First choice | Second | Why |
|---|---|---|---|
| **Master concept** that must match a reference layout AND apply a specific style (e.g. "low-poly version of THIS concept") | **Azure gpt-image-2 `/images/edits` endpoint** with api-version `2025-04-01-preview` (direct HTTP call; current MCP exposes only `text_to_image`) | `image-azure` `text_to_image` (gpt-image-2) with a long structural prompt | The edits endpoint accepts the source image and restyles in-place — preserves layout 1:1. The text-to-image fallback can do well via long structural prompts but element density usually drops. Image-to-image with Flash / Hunyuan tends to either keep source style (no restyle) or redraw the layout (no fidelity); only consider after exhausting Azure paths. |
| Master concept where reference layout is loose (vibes only) | `image-jimeng` `text_to_image` (Chinese prompt OK) | `image-gemini` `text_to_image` | Strong stylized output, fast. |
| Per-piece kit asset (one card on a neutral background) | `image-jimeng` `image_to_image` (after MCP restart for studio mode) | `image-gemini` `image_to_image` | Locked-spec consistency from a reference image. |
| Bulk variation of an approved single asset | `image-jimeng` `image_to_image` | — | Highest layout consistency across variants. |
| Style transfer with multiple references (content + style) | `image-gemini` `image_to_image` (multi-input) | — | Only Gemini accepts multi-image inputs. |

### Tool gotchas (must check before calling)

- `image-azure` requires a JSON credentials file at `vag_mcp/config/azure-image-credentials.json` with `AZURE_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`, `AZURE_AUTH_STYLE` (`api-key` for Cognitive Services endpoints, `bearer` for plain Azure OpenAI). If creds are missing, ask the user — do not improvise.
- `image-azure` (gpt-image-2) max **landscape** aspect is **3:2** (1536×1024). No 16:9 native — call this out when delivering a vista master.
- `image-azure` `quality: high` takes **~3 minutes** per call. Use sparingly; never call it inside a tight loop.
- The `image-azure` MCP currently only exposes `text_to_image` — but the underlying Azure deployment **also serves `/images/edits`** for image-based restyle. Call it directly via HTTP (multipart form: `image` file + `prompt` + `size` + `n` + `quality`) when you need structure-preserving style transfer. Required api-version: **`2025-04-01-preview`** (older `2024-02-01` returns 404 for edits).
- `image-jimeng` `image_to_image` was upgraded to accept absolute local paths in studio (stdio) mode (param renamed from `image_url` to `image_path` / `image_paths`). If a call still fails with "invalid url specified," **the running MCP is stale** and Cursor needs to restart MCPs (Settings → MCP toggle, or `Developer: Reload Window`). Cursor caches the old descriptor until restart.
- `image-gemini` quota frequently blocks `gemini-3-pro-image-preview` (429 RESOURCE_EXHAUSTED). Plan around this. Optional escape hatch: set `GEMINI_BASE_URL` env var in `.cursor/mcp.json` to route at an alternative gateway with separate quota.
- Hunyuan reliably restyles but drifts colors (e.g. dark spires → purple crystals). Always pair with strong negative prompts naming the drift artifact.
- `image-jimeng` (the legacy/HTTP variant) requires a **public URL** for `image_url`, not a local path. Studio mode (post-upgrade) uses `image_path` instead. Don't mix them.

### Master concept workflow (Phase 3.1)

When the user has a reference image and a target style:

1. **Best path — Azure gpt-image-2 `/images/edits` endpoint (direct HTTP, bypassing the MCP).** The current `image-azure` MCP only exposes `text_to_image`, but the same Azure deployment also serves `/images/edits` which accepts the source image as multipart input and restyles it in place. This preserves the source layout 1:1 while cleanly applying the target style — the cleanest solution available for "low-poly version of THIS concept" type asks. Required setup:
   - api-version: **`2025-04-01-preview`** (the older `2024-02-01` returns 404 for edits on gpt-image-2).
   - Endpoint URL pattern: `{AZURE_OPENAI_ENDPOINT}/openai/deployments/{deployment}/images/edits?api-version=2025-04-01-preview`.
   - Auth header: `api-key: <key>` (for Cognitive Services endpoints).
   - Multipart fields: `image` (the source PNG bytes), `prompt` (style + preservation instructions), `size` (e.g. `1536x1024`), `n=1`, `quality=high`.
   - Response shape: same as `/images/generations` — `data[0].b64_json` holds the result.
   - Latency: ~3 minutes per call at quality=high.
   - Reference helper: `_call_azure_edit.py` in this skill (or in the project assets folder) — a thin requests wrapper. Copy/adapt as needed.
   - Prompt anatomy: lead with "Convert this exact concept art scene to a [target style] — PRESERVE the source image's exact composition, camera angle, and the position of every [list of element categories]. Replace ONLY the surface rendering style." Then enumerate per-element transformation rules ("rocks become triangulated facets…"). Finish with explicit DO NOT directives naming both stylistic forbidden artifacts (no painterly brushwork, no specular) and known-drift artifacts (no purple crystals if Hunyuan-style drift is a concern).
2. **Fallback — Azure gpt-image-2 `text_to_image`** via the `image-azure` MCP. Use a precise structural prompt that enumerates every locked element of the reference by region ("left third: 8–10 mushroom-cap hoodoos clustered on layered plateaus; center: 3–5 dark angular spike towers; right third: ocean with two faceted sea arches and N stacks; …"). Element density tends to drop relative to the reference, but layout is roughly faithful.
3. **Last resort — Gemini.** `image-gemini` `image_to_image` with `gemini-3-pro-image-preview` is decent at structure-preserving style transfer but is frequently 429-blocked. If 429, fall back to dual-reference with `gemini-2.5-flash-image` (content image + style image) — Flash tends to either keep source style (failed restyle) or redraw the layout (failed structure), so expect mediocre fidelity.
4. **Iteration tracking.** Save every iteration as `masters/01_<vista_slug>_v{N}.png` (or `_v{N}_<provenance>.png` if it helps later auditing, e.g. `_v9_azure_edit.png`). Surface every candidate in the HTML sheet under a "Master Iteration Trail" section with star ratings on **layout fidelity** vs **style purity** — let the user see the trade-offs visually, not just verbally.
5. **Promotion.** When the user picks a winner, copy it to `masters/env_master_<slug>_v{N}.png` (the placeholder-tag name) so the build script picks it up. Restore the "Approved Master" hero card; demote losing candidates with `已弃 / superseded` badges but keep them visible so the methodology is auditable.

### General rules across all tools

- Prompts must include no text, no labels, no writing on the image unless the user wants UI text assets.
- For modular environment kits, keep a locked presentation spec across all candidates: same camera angle, same neutral background, same lighting direction, same material palette, and same outline/low-poly treatment. If candidates drift in color or lighting, normalize or regenerate before publishing sheets.
- Do not reject an entire modular sheet when only individual pieces fail. Track accepted/rejected pieces and rebuild the sheet from approved assets.
- The HTML build script (see below) supports `masters/` and `individuals/` subfolders for placeholder PNGs. Never duplicate large PNGs at the project root — let the resolver find them in subfolders.

## Excel export

- Template path may be user-specific; confirm fill_xlsx.py TEMPLATE path.
- User must close Excel if the file is locked.
- Source the per-piece rows directly inside fill_xlsx.py (Python list/dict) or from a sibling JSON. Do not introduce a CSV intermediate.

## HTML embeds the xlsx (self-contained delivery)

The Phase-4 HTML sheet must be self-contained: opening it on a clean machine with no other files must show both the concept gallery and the full asset list, and let the user download the .xlsx with one click.

Pattern:

- **Build script (PowerShell)** resolves `{{TAG}}` placeholders against, in order, (1) `_<tag>.fragment.html` (raw HTML inline), (2) `<tag>.png` at project root, (3) `masters/<tag>.png`, (4) `individuals/<tag>.png` (base64 data URI). The dual resolver is what lets data tables and image cards share the same templating system; the subfolder fallback keeps working folders clean.
- **Embed script (Python)** — e.g. `_build_xlsx_embed.py` — reads the xlsx via openpyxl, generates a fragment file `_asset_table.fragment.html` containing:
  - a "Download .xlsx" button whose `href` is a base64 data URI of the full xlsx binary,
  - a table with one row per asset (category-grouped), with per-row thumbnails resized to 80×80 (read from `_thumbs/`, NOT the 300×300 xlsx versions — payload size matters).
- **Template** holds a `{{ASSET_TABLE}}` placeholder and the table CSS (sticky headers, priority badges, zebra rows). Headers, captions, and labels follow the Chinese-primary localization established for the xlsx.
- **Audit scripts** must skip fragment placeholders so they do not flag `ASSET_TABLE` as a missing PNG. Convention: if `_<tag>.fragment.html` exists, the placeholder is a fragment, not an image.
- **Iteration trail pattern** — when master concept iteration produces multiple candidates (e.g. v2/v4/v6/v7/v8), keep them all in the page under a "Master Iteration Trail" section with placeholder names like `cand_v8`. Star-rate each on layout fidelity and style purity in the card note; mark the winner with an `approved ✓` badge and a green border. This makes the trade-off auditable for future maintainers and is also a rich record for skill self-improvement.

Size budget: a 70-row environment kit lands around 20 MB total HTML (≈10 MB concept PNGs + ≈6 MB rendered table with thumbs + ≈4 MB embedded xlsx). Acceptable for browsers; if it grows past ~40 MB, drop the xlsx embed and link to a relative file.

PowerShell encoding gotcha: any `.ps1` build script that contains Chinese characters in string literals (build-stamp text, etc.) must be saved with a UTF-8 BOM, or Windows PowerShell 5.x will read it as ANSI and the parser will reject the file. After editing such a script with a non-BOM-aware tool, prepend `EF BB BF`.

## Token efficiency

- Long reference tables live under refs/; scripts under scripts/; read only when needed.
