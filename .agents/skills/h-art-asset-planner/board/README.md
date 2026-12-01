# Art Asset Miro Board

Visual workflow for **H_ArtAssetPlanner**: each lane is a phase, each card is a step with:

- **Prewrite for AI** — reusable agent instruction (edit per project if needed)
- **Your adjustments** — feedback and constraints for the current run
- **Copy full prompt** — copies prewrite + adjustments + project name for pasting into Cursor
- **Reference image URLs** — type/paste URLs, **drag files onto a card**, or **paste pictures from the clipboard** (Ctrl+V) while focus is inside that card or on the **current step** (green outline). Large embeds are summarized in “Copy full prompt”.
- **Status** — pending / in progress / done / blocked

## Controls

| Action | Input |
|--------|--------|
| **Previous / Next step** | Toolbar **← Prev** / **Next →**, or **Alt+←** / **Alt+→** |
| **Done & next** | Toolbar **Done & next** sets status to Done and moves focus — **Alt+Enter** |
| Current step | Green outline; click a card (not inputs) to focus it. Counter: **Step N / M** |
| Pan | Space + drag on empty board, or middle-mouse drag |
| Zoom | Ctrl + mouse wheel |
| Reset zoom/pan | `0` key |
| Save | Auto-saves to browser `localStorage`; **Save** forces flush |

## Repeatable workflow

1. Edit `data/default_project.json` to change default lanes/steps (or only use the UI and Export JSON).
2. Run `..\scripts\rebuild_embed.ps1` so `index.html` stays valid for offline `file://` open.
3. Open via `..\scripts\open_miro_board.ps1` or `serve_miro_board.ps1`.
4. At milestones: **Export JSON** and commit the file next to your `assets/` folder (e.g. `mygame_board_state.json`).

If **Copy full prompt** fails (some browsers block clipboard on `file://`), use **serve_miro_board.ps1** and open `http://127.0.0.1:8765/`, or paste from the alert fallback dialog.

## Files

| File | Role |
|------|------|
| `index.html` | Shell + styles |
| `board-app.js` | Pan/zoom, render, storage |
| `data/default_project.json` | Factory default board (source of truth for template) |
| `../scripts/embed_default_json.py` | Inlines JSON into `index.html` |
| `../scripts/inline_board_app.py` | Inlines `board-app.js` into `index.html` (required for `file://`) |
| `../scripts/rebuild_embed.ps1` | Runs embed + inline (use after editing JSON or `board-app.js`) |

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Blank page or no cards | External `board-app.js` is blocked on many browsers for `file://`. Use the repo’s `index.html` after `rebuild_embed.ps1` (script is inlined). |
| Red error banner | Bad embedded JSON or corrupt `localStorage`. Click **Reset to default** or clear site data for this file. |
| Clipboard blocked | Use `serve_miro_board.ps1` and open `http://127.0.0.1:8765/`. |
