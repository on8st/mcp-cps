# 0006 The dashboard as an editor of the user's configuration (a small web CPS)

Status: accepted by the owner (2026-12-17). Builds on 0005 (four layers in a private folder). Built (steps 1-5). Superseded by 0007 (2026-12-18): its pages were removed in one cut; the configuration folder and the safeguards below carry over.

## Problem

0005 puts a user's radios in YAML files (channel database, templates, devices, build). Editing those by hand is
error-prone, and with more than one radio connected the user must know which USB port is which radio.

## Decision

The existing dashboard gets an edit mode for the user's private folder. It edits files; it never writes to a radio.

- **Off by default, this machine only.** Started through MCP (`dashboard_start(config_dir=...)`); binds to
  127.0.0.1; without `config_dir` it stays read-only as before.
- **Edits files; programs a radio only through the service's chain, with the owner's two-step approval.**
  Reading a radio (a backup) is allowed from the dashboard (owner, 2026-12-17). Programming was added on the
  owner's request the same day (the Program tab): build -> stage (the diff) -> the owner ticks "I have read this
  diff" and types the radio's file name (approve) -> the owner types the confirm phrase `WRITE <device> <token>`
  (commit). The service then takes a fresh backup, stops if the radio changed outside radio-maintained records,
  rebases the approved changes, writes, reads back and compares. A backup of the same radio can be put back the
  same way. An agent never clicks these: the MCP rule (approve only after the human approved the diff in the
  conversation) and the repository's no-radio-writes rule still apply to agents.
- **Safe writes.** Every change is validated (frequency range, colour code, timeslot, contact exists, name length),
  written atomically (temporary file, then rename), and the previous version kept under `.history/` (undo).
  The folder is refused when it lies inside an mcp-cps checkout; file names are letters, digits, `-` and `_`.
- **Forms only, with a token.** Every POST carries a per-run token from the page, must be a form post, and must be
  addressed to the dashboard's own host, so another web page on the same machine cannot post to it.
- **Several radios at once.** A radio is known by its fingerprint (`radio_id` of the service: a hash of its
  identify reply, not the serial number), not by its USB port. `devices/<radio>.yaml` stores that fingerprint once
  the user binds it; a fingerprint belongs to one file only, and a file of one model refuses a radio of another.
  The service already binds an approval to the radio's fingerprint and codeplug hash, so a diff approved for one
  radio cannot be written to another.
- **Evidence levels decide what can be edited** (next steps): settings at level 3-4 for the target model are
  editable and built; level 2 is shown read-only with its reason; the build leaves it out and reports it.

## Steps

1. Channel database (channels/, contacts/): list, filter (name, tag, mode, file), add, change, delete, undo.
   Radios: bind by fingerprint, read. A hand change in an imported file is marked `edited` and survives the next
   import (`repeaters import --to-config`). **Done.**
2. Templates (YAML editor with validation, live preview of the inherited result, settings catalogue search) and
   radios (model, name, DMR ID, templates, own setting overrides). **Done.** Zones and scan lists are edited in
   the template text; no drag-and-drop.
3. `mcp-cps build DEVICE --config DIR [--backup FILE]` and the build page: merged plan, what was left out and why,
   the diff against the bound radio, "ready for approval" writes `build/<radio>.plan.yaml`; the MCP tool
   `stage_build` stages it (diff, approve, commit). **Done.**
4. Evidence badges per setting and model (level 1-4) in templates, the catalogue search and the build. **Done.**
5. Program tab: stage, two-step owner approval, write with backup and read-back; restore a backup. **Done.**
