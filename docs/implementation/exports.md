# Exports

Requirements as files for people outside the platform. Backend module: `app/modules/exports` (owns
no tables; it reads other modules' contracts). Frontend: `features/exports/ExportDialog.tsx`.

## Where

An **Export** button on the project page (several requirements), in the requirement header, in
Versions & changes, and on Handoff ("Export package"). All open the same dialog.

## What can be chosen

- **Requirements:** on the project page, all of them, a status or stage, or ticked ones (at most 200).
- **Version:** the current version, or an approved baseline. For one requirement also any earlier
  baseline. For a project, "Approved baselines only" lists only requirements that have one.
- **Format:** Word, Excel, PDF, Markdown, JSON.
- **Sections:** confirmed answers, decisions, reviews and sign-offs, quality and open points, changes
  since the last approved version. Description and specification are always included.

Word, PDF and Markdown draw the same blocks (`document.py`), so they always say the same thing.
Excel has one sheet per topic. JSON keeps the `ai-sdlc.requirement-spec/v1` shape for one
requirement; several are wrapped in `ai-sdlc.requirement-set/v1`.

## Rules

- Every page carries the project's data level and a mark: DRAFT, APPROVED BASELINE, and so on. A
  file that mixes them says CONTAINS DRAFTS on its cover, and each requirement keeps its own mark.
- A baseline shows what was true when it was approved: its snapshot, and only the answers, decisions
  and sign-offs up to that moment.
- AI suggestions nobody confirmed are left out, and the file says how many. If they are asked for,
  each one is marked. Items a person wrote but nobody confirmed are marked "Not confirmed yet".
- The person must be able to see the project. Every export is written to the audit trail
  (`requirement.exported`) with the format, the requirements and the sections.
- Excel cells are always text, so an answer that starts with `=` cannot run as a formula.

## API

`POST /projects/{project_id}/exports` returns the file. It replaced
`GET /requirements/{id}/export`, which was not audited and did not mark AI suggestions.

## Known limits

- PDF does not lay out right-to-left scripts such as Arabic or Urdu correctly. Use Word for those.
- PDF uses DejaVu Sans, installed in the container image. An API run without it falls back to a font
  that covers Western European text only.
- The contents list in Word links to each section but has no page numbers.
