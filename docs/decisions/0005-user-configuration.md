# 0005 User configuration: channel database, templates, devices, one build per radio

Status: accepted by the owner (2026-12-17), design. Builds on `mcp-dmr init-config` (`profiles/`, `devices/`).

## Problem

A user keeps one set of channels and preferences and wants it on several radios, possibly of different makes. Today
a profile is the export of one radio (`export_codeplug ... yaml`): it mixes the channels, the layout of zones and
scan lists, and Hytera-shaped settings, and it is applied radio by radio with `stage_from_file`. There is no place
for "the channels I know", no way to say "this radio gets the portable set plus the event set", and no check that a
setting can actually be written on the target model.

## Decision

Four layers in the user's private folder, merged per radio by a build step, filtered on what that model can write
with evidence, and applied through the existing chain.

| Layer | What | Vendor-neutral | Files |
|---|---|---|---|
| 1. Channel database | every channel and talkgroup the user may use: one source of truth | yes | `channels/*.yaml`, `contacts/*.yaml` |
| 2. Templates | what goes on a radio: a selection of channels, zones, scan lists, settings with abstract names | yes | `templates/*.yaml` |
| 3. Devices | one physical radio: model, DMR ID, name, which templates, its own overrides | no | `devices/<radio>.yaml` |
| 4. Build plan | the merged, checked result for one radio, before it becomes codeplug changes | yes (generated) | `build/<radio>.plan.yaml`, `build/<radio>.report.md` |

```
my-radios/                         private (own git repository, never public)
  channels/
    repeaters-be.yaml              written by import_repeaters (Brandmeister + ON0); refreshed from time to time
    simplex.yaml                   own simplex, PMR, hotspot channels
  contacts/
    talkgroups.yaml
    people.yaml                    private contacts: other people's personal data
  templates/
    base.yaml                      settings for every radio
    portable.yaml                  extends base: channels and zones for a handheld
    mobile.yaml                    the same for the car (wider coverage)
  devices/
    <radio>.yaml                   one file per radio
  build/                           generated; committing it is optional
    <radio>.plan.yaml
    <radio>.report.md
  .gitignore                       *.packed, *.plain: backups never in git
```

### File shapes (fictional values)

`channels/simplex.yaml`: facts about a channel only, nothing about a radio.
```yaml
channels:
  - name: Simplex DMR 1
    mode: dmr                       # dmr | fm
    rx_hz: 433450000
    tx_hz: 433450000
    colour_code: 1
    timeslot: 1
    tx_contact: TG 99               # a name from contacts/
    tags: [simplex, dmr]
```

`templates/portable.yaml`: selection and layout, vendor-neutral.
```yaml
extends: base
channels:
  include:
    - tags: [simplex]
    - file: repeaters-be
      rule: coverage                # the repeater planner's range rule
      radio: portable
  exclude:
    - name: Calling FM
zones:
  - name: Simplex
    members: {tags: [simplex]}
  - per_province: true
scan_lists: {per_zone: true}        # one per zone; each channel's own list = its home province
settings:                           # abstract names; each driver maps them to its own fields
  vox: false
  tx_timeout_s: 60
```

`devices/<radio>.yaml`: everything that belongs to one radio and is never copied to another.
```yaml
model: HM785                        # selects driver, band and capacities
match: {radio_id_hash: "…"}         # privacy-safe hash, never the serial number
radio_name: CAR-1
dmr_id: 1234567
templates: [portable, event]        # order = precedence
overrides:
  settings: {tx_timeout_s: 180}
  channels:
    - {name: Simplex DMR 1, power: low}
policy: {overflow: report}          # too many channels: leave out and report, never cut silently
```

### Build: `mcp-dmr build devices/<radio>.yaml` (or `--all`)

1. Merge the device's templates in order (`extends` first), then the device's overrides.
2. Resolve the selections against `channels/` and `contacts/`; plan zones and scan lists.
3. Check against the model's driver: band limits, capacities (channels, zones, 31 channels per scan list).
4. **Filter on validated fields.** Lists (channels, contacts, zones, scan lists, RX groups) pass when the model's
   support matrix marks them writable. A setting passes only when its field has status 3 or 4 on that model
   (`fields_validated.tsv`, computed from evidence; `CONTRIBUTING.md`, "Field status and evidence"). A setting at
   status 2, or one the model does not have, is left out and reported.
5. Translate abstract settings to the model's fields (a mapping table per driver, e.g. `vox` -> the VOX field of
   the HP785).
6. Write `build/<radio>.plan.yaml` (the complete, vendor-neutral result) and `build/<radio>.report.md` (everything
   left out, with the reason: out of band, list full, not on this model, not validated).

### Apply: per radio, unchanged chain

The driver turns the plan into changes on the radio's current codeplug (from a fresh backup), then **stage -> diff
-> the owner's approval -> write -> read back -> compare**. A fleet is one diff and one approval per radio. Device
values (DMR ID, radio name) come only from `devices/`, never from a template.

## What exists and what is new

| Exists | New |
|---|---|
| `devices/*.yaml` (model, name, DMR ID, profiles) | `templates/` with tag selection, `extends`, abstract settings |
| profiles in the `export_codeplug` shape (Hytera) | `channels/` and `contacts/` as a database of their own |
| `import_repeaters` writes a profile | the same import writes `channels/repeaters-<area>.yaml` |
| `stage_from_file` per radio | `mcp-dmr build`: merge, check, filter, report, one plan per radio |
| field catalogue and `fields_validated.tsv` per model | the abstract-setting mapping table per driver |

Existing profiles keep working: a profile is a template whose channels are listed inline.

## Consequences

- One change in `channels/` reaches every radio whose templates select it, at the next build.
- Different makes share the database and the templates; only `devices/` and the driver differ.
- The report makes every limitation visible before anything is staged.
- Nothing here writes to a radio: the build produces files; writing stays behind the approval chain.
