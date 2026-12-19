# 0007 The dashboard for everyday use: one configuration, every radio, one deliberate write

Status: accepted by the owner (2026-12-18). Replaces the dashboard of 0006 in one cut (owner: no old pages kept).
Builds on 0005 (the private folder) and 0006 (its safeguards: atomic saves, history, fingerprint binding).

## Problem

The 0006 dashboard follows the files: channel database, templates, radios, build, program. A user thinks in
radios ("put this repeater on my radios", "is my portable up to date?"). Writing took three confirmations (tick,
type the file name, type `WRITE <device> <token>`), and words such as template, profile and devices yaml are
the tool's, not the user's.

## Decision

**One page, three tabs: Radios, Repeaters, Versions.** In the style of the project site (dark, the mode colours).
Vanilla JavaScript, no build step, no external resources (the map draws its own rings: nothing leaves the machine).
It always works on a configuration folder (`dashboard_start(config_dir=...)`); the read-only mode and the 0006
pages (channel database, template text editor, build, program) are gone. Templates written by hand still build;
the command line (`mcp-cps build`, `template`) stays for them.

- **One configuration for every radio, with exceptions per radio.** The dashboard manages two templates in the
  user's folder: `alle-radios` (every radio lists it first) and `<radio>-eigen` (only that radio, last). A new
  channel or zone goes to every radio unless the user picks "only this radio". What a radio cannot hold (a mode,
  its band, its capacity) is shown as a grey note under the item ("not on this radio: outside the band"), not
  as an error. Zones that came from a radio's own template are edited in place. Keys and sound are per radio
  (models differ). Templates the user wrote by hand keep working and are shown as they are.
- **A status per radio.** Up to date / N changes ready / changed outside the dashboard (the radio differs from
  what the last write left) / firmware changed (writing closed until the new image validates) / not connected
  (with what to check, per radio family) / read only (no driver yet: DM-32, UV-5R Mini).
- **Zone options.** "Scan list = this zone" (on by default) and "roam over this zone" (the roam list of 0x079).
- **Writing: hold one button for 1.5 s.** "Show what changes" builds and stages the diff; the server answers with
  the diff and a one-time write key: the staging token plus a hash of the diff. The key is bound to the radio
  (the service binds the token to its fingerprint and codeplug hash), to the backup it was made against, and to
  the diff on screen: any edit after staging, or a different diff at write time, refuses the key. Holding the
  button sends it; the service then runs its own chain unchanged: fresh backup, stop if the radio changed,
  rebase, write, read-back that must match. Progress and each step are shown.
- **Undo.** "Undo the last write" stages the backup taken just before that write as a restore; the same hold puts
  it back. Versions lists the radio's backups; any of them can be put back the same way.
- **Always current (owner, 2026-12-18).** What the page shows follows what happens elsewhere, the agent's changes
  included: the page asks every 2.5 s for a short hash of the folder (every file except build/ and hidden folders),
  the radios (connected, read, last backup), the last writes and running jobs, and fetches again only when it
  changed. No radio is talked to; USB is enumerated at most every 5 s. A form being edited is not overwritten (the
  update follows when it closes); a diff on screen is marked "changed since: look again". The server refuses a
  write key when the folder changed after the diff was made, by the page or by the agent.
- **Edits are undoable too.** Every saved edit shows "Saved · Undo" (the folder's `.history/`).
- **New radios.** A connected radio no file is bound to gets a card: read it; a known model can be added in one
  step (first backup, a radio file bound to its fingerprint, a template made from the radio so building it gives
  no changes); a related or unknown model stays read only, with "copy fingerprint" for an issue.
- **Repeaters tab.** Search near a locator or position (the repeater sources of `docs/repeaters.md`), see them on
  rings around the position, how many fit each radio's band, add one for every radio (DMR: one channel per
  timeslot) into a zone, and "hold to write all radios" (one after the other, stopping at the first failure).
- **The boundary stays the rule, not the button.** An agent never presses the write button; the MCP rule (approve
  only after the human approved the shown diff in the conversation) still holds. H: a shell agent could imitate a
  browser; the per-run token in the page and the host check stop other web pages, not a local program the user
  runs. JSON posts need the `X-Token` header and `Content-Type: application/json`.

## Not in v1

- "Take over from the radio" (copy a change made on the radio into the configuration): v2.
- Region outlines on the map (rings only).
- Fix buttons beyond reading, firmware check and shortening a name.
- DM-32 and UV-5R Mini writes (no mcp-cps driver; written with their own tools).

## Phase 3: import your own files

A user's own lists (a CSV from another CPS, a spreadsheet, a club's repeater list, any format) come in through
the agent, not through a fixed importer. Place in the page: an "Import" button on the Channels card and in the
Repeaters tab opens a drop zone. The page stores the file unchanged in the folder (`imports/<name>.<ext>`) and
shows a short line for the agent: "import imports/<name>.csv". The agent reads the file, proposes a mapping to
the channel fields (the `sources/*.yaml` format of `docs/repeaters.md`: fields map, mode map, active values),
shows the user the first rows as they would come out, and on the user's OK saves the mapping next to the file.
The page then shows the result like any edit: new channels with "for all radios / only this radio", Saved ·
Undo, and the radios' status turns to "changes ready". Re-importing the same file reuses the saved mapping
without the agent. Nothing is written to a radio by the import itself.

## Where

`src/hytera_mcp/webapp.py` (logic), `src/hytera_mcp/dashboard.py` (HTTP: `/api/...`), `src/hytera_mcp/web/` (page),
`tests/test_webapp.py` (fake radios: layers, status, edits, stale key, write, undo, HTTP).
