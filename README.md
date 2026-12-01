# A2Z DSA Course Roadmap — offline clone

A local clone of the A2Z sheet, updated with the current content from
<https://takeuforward.org/prep-hub/strivers-a2z-dsa-sheet> (495 topics across
20 steps and 84 sub-steps). Every question has a **Solution** button that opens a
dialog where you can save your solution/notes and remarks. Everything is stored
in your browser's `localStorage`.

## Run it

You can simply open `index.html` in a browser. The page tries to fetch `a2z.json`
and automatically falls back to the bundled `a2z-data.js`, so it also works from
`file://`.

For the most consistent storage origin, serve the folder instead:

```bash
cd a2z_old_sheet
python3 -m http.server 8000
# then open http://localhost:8000/
```

## Features

- Official roadmap content from takeUforward: 20 steps, 84 sub-steps, 495 topics.
- Progress checkboxes, collapsible steps, links, and progress bars.
- **Solution** column on every question row.
- Solution dialog with:
  - a large code/notes textarea,
  - a remarks textarea,
  - quick remark options (`Understood`, `Needs revision`, `Doubt`, `Important`, `Revise again`),
  - Save, Delete, and Close actions,
  - `Ctrl/Cmd + Enter` (or `Ctrl/Cmd + S`) to save and `Esc` to close,
  - a green dot on the row button when a solution/remark exists.
- Existing progress and solutions are restored automatically on reload.

## Where data is stored

| Key | Contents |
| --- | --- |
| `dsaRoadmapProgress` | Completed checkbox state (original feature). |
| `dsaRoadmapSolutions` | Solutions and remarks, keyed by question id. |

Example entry:

```json
{
  "srinpttpt": {
    "solution": "// your code or notes",
    "remarks": "Understood\nNeeds revision",
    "updatedAt": "2026-11-28T10:09:15.924Z"
  }
}
```

To clear saved solutions, open DevTools → Application → Local Storage and delete
`dsaRoadmapSolutions` (or use the Delete button in a question's dialog).

## Updating the content

The sheet can be refreshed from takeUforward with:

```bash
python3 scripts/update_content.py
```

The script downloads the official page, extracts the embedded syllabus, keeps
existing question ids where the old and new sheet refer to the same problem, and
regenerates both `a2z.json` and `a2z-data.js`.

## Files

- `index.html` — page, styles, and app logic (including the solution feature).
- `a2z.json` — current roadmap data.
- `a2z-data.js` — bundled copy of the data used as an offline fallback.
- `scripts/update_content.py` — regenerates the data from takeuforward.
- `assets/logo/` — platform icons from the original site.
