# Repeaters: from public directories to channels and zones

`find_repeaters` and `import_repeaters` (MCP), or `mcp-dmr repeaters find|import` (CLI), turn public repeater directories into channels, contacts and zones. Vendor-neutral: they produce a normal profile, applied through the usual chain (stage → diff → approve → commit). Nothing here touches a radio.

## Sources

| Mode | Source | Coverage | What it gives |
|---|---|---|---|
| DMR | [Brandmeister](https://brandmeister.network) API (`api.brandmeister.network/v2`) | worldwide; country → master table in `sources.BM_MASTERS` (Belgium: 2061) | frequencies, **colour code**, **last seen**, antenna height, **static talkgroups per timeslot** |
| FM | [ON0 register](https://on0.be) (`on0.be/api/public/repeaters`, by ON6URE, hosted by RF.Guru) | Belgium | frequencies, CTCSS access tone, antenna height, postcode, on-air status |

Both are public, key-less APIs. Responses are cached in the data folder (10 minutes; talkgroups 1 hour) to keep the load low. We found no published terms for the Brandmeister API; if you know them, open an issue.

Other countries: DMR works wherever the country's Brandmeister master is in `BM_MASTERS`. FM needs a source per country: contributions welcome (`sources.py`: a fetch + a `parse_*` returning `Repeater` objects, with a test on fictional data).

## Selection

- **DMR:** 6-digit repeater IDs of the chosen country, duplex, with a colour code, **seen within `max_age_days` (default 30)**. Silent repeaters are listed as skipped, with their last-seen date.
- **FM:** outputs that are on air, with an input frequency, not receive-only. ON0's DMR/DV entries are not used: Brandmeister is the DMR reference.
- **Band:** only repeaters whose output and input fit the radio's band (from its codeplug).

## Channels

- **FM:** one analog channel; rx = repeater output, tx = input, `tx_tone` = the access tone, `rx_tone` open. Name: the callsign (with the frequency when one callsign has several outputs).
- **DMR:** one digital channel per timeslot (`ON0XYZ TS1`, `ON0XYZ TS2`), the repeater's colour code, TX contact = the first static talkgroup on that slot; without one: TS1 = the national talkgroup (country code, e.g. 206), TS2 = TG 9 (local). Missing talkgroup contacts are added as `TG <n>`.
- **Existing channels are matched on frequency** (and timeslot), not on name: they are reused, never duplicated. A different colour code (DMR) or access tone (FM) is proposed as an update to that channel, visible in the diff.
- Names are at most 16 characters and unique; a taken name gets `~2`.

## Zones per province (Belgium)

One zone per province (plus Brussels). A repeater is in the zone of its **own province** (from the ON0 postcode, else from its coordinates) and, with rule:

- **`coverage`** (default): of every province its **estimated range** reaches. Range = radio horizon between the repeater antenna (height from the source, default 20 m) and your radio: `portable` (1.5 m) or `mobile` (2 m, ×1.25), capped at 80 km, plus `margin_km`. A high mast in Antwerp joins Flemish Brabant; a low one does not. This is an estimate, not a coverage prediction.
- **`border`**: of every province within `border_km` (default 25) of its border.

Order in a zone: own province first, then neighbours from near to far. A channel exists once; zones only refer to it. A zone name already used on the radio gets ` RPT`. Province borders: Statbel statistical sectors 2026 (CC BY 4.0), dissolved and simplified to ~150 m (`research/scripts/build_be_provinces.py`).

Per device: set `radio: mobile` for a car radio, so the HM785 gets wider zones than the HP785.

## Scan lists

A channel can be a member of several scan lists, but has exactly **one own scan list** (the one scanned when you start scanning on that channel). The import creates **one scan list per province**, with the same order as its zone (own province first, then reachable neighbours), at most 31 channels (entry 0 of a scan list is always "Selected"). Each imported channel's **own scan list** is set to its home province's list, resolved by name when the change is applied. Channels whose home province got no list keep their current own scan list. When the radio has no free scan lists left, the lists that did not fit are reported under `scan_lists.not_applied_capacity`.

## Use

```sh
mcp-dmr repeaters find --near JO20ex --radius 30            # live, stores nothing
mcp-dmr init-config ~/my-radios                             # once: your private folder
mcp-dmr repeaters import --backup ~/.local/share/mcp-dmr/backups/<radio>/<file>.packed \
    --out ~/my-radios/profiles/repeaters-be.yaml [--rule border --border-km 25] [--radio mobile]
```

Add `--to-config ~/my-radios` to also split the result into your channel database (`channels/repeaters-be.yaml`, `contacts/talkgroups.yaml`) and a template with the zones and scan lists (`templates/repeaters-be.yaml`); your own changes to imported channels (marked `edited`) survive the next import. Then build a radio with `mcp-dmr build <radio> --config ~/my-radios` or the dashboard (decision 0006).

Or, in your MCP client: `stage_from_file <device> ~/my-radios/profiles/repeaters-be.yaml`, review the diff, approve, commit. The profile file starts with the sources and settings used; it refuses to be written inside an mcp-dmr checkout. Re-run the import to refresh; repeaters that disappeared are not deleted automatically.
