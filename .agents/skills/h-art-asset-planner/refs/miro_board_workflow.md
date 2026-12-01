# Miro board workflow (H_ArtAssetPlanner)

## Purpose

Replace ad-hoc chat with a **visual lane + card** layout so each phase has:

1. A **fixed prewrite** the agent should follow.
2. A **free-form adjustment** field the human edits per iteration.
3. A **single button** to copy the combined prompt into Cursor.

## Default lanes (editable in JSON)

1. **Brief & locks** — Game brief; style vocabulary.
2. **Lists & audit** — Optional alt concept; category lists; self-audit.
3. **Concept art** — Master sheets; individuals; cohesion check.
4. **Data export** — HTML sheet (with xlsx embedded as base64 download + rendered data table); Kubee Excel. (CSV is intentionally not produced.)

## Customizing the template

1. Edit `board/data/default_project.json` (lanes, steps, `aiTemplate` strings).
2. Run `scripts/rebuild_embed.ps1`.
3. In the browser, **Reset to default** loads the new embedded JSON, or **Import JSON** a saved file.

## Team handoff

Export the board JSON when handing off to another artist or session. The file is plain UTF-8 JSON and can be diffed in Git.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Blank board on file open | Run `rebuild_embed.ps1`; or use `serve_miro_board.ps1` |
| Clipboard denied | Browser may block clipboard on `file://` — use HTTPS/localhost or copy from the prompt dialog |
| Lost work | Board auto-saves to `localStorage` for that origin; export JSON before clearing site data |
