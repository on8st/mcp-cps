# Repeaters: from public directories to channels and zones

`find_repeaters` and `import_repeaters` (MCP), or `mcp-cps repeaters find|import` (CLI), turn public repeater directories into channels, contacts and zones. Vendor-neutral: they produce a normal profile, applied through the usual chain (stage → diff → approve → commit). Nothing here touches a radio.

## Sources

Every source is a plugin (`src/mcp_cps/repeaters/plugins/`). mcp-cps ships **the code only, no repeater data**: each list is fetched by you, from the source, when you ask. `mcp-cps repeaters sources` (or the MCP tool `list_repeater_sources`) shows them all, with their terms and whether a needed key is set.

| Source | Modes | Coverage | Key | What it gives |
|---|---|---|---|---|
| [Brandmeister](https://brandmeister.network) (`api.brandmeister.network/v2`) | DMR | world-wide; the masters of a country come from `countries.yaml` or the API's master list | — | frequencies, **colour code**, **last seen**, antenna height, **static talkgroups per timeslot** |
| [ON0 register](https://on0.be) (`on0.be/api/public/repeaters`, by ON6URE, hosted by RF.Guru) | FM | Belgium | — | frequencies, CTCSS access tone, antenna height, postcode, on-air status |
| [RSGB ETCC](https://ukrepeater.net) (`api-beta.rsgb.online/all/systems`) | FM, DMR | United Kingdom | — | the national coordinator's list: status, access tone, colour code, locator (location = locator centre), antenna height |
| [RadioID](https://radioid.net) (`radioid.net/static/rptrs.json`) | DMR | world-wide | — | DMR repeaters of **every network** (Brandmeister, DMR+, TGIF, ...), colour code, talkgroups per timeslot. **No coordinates**: a RadioID repeater gets its place from another source that lists it (same DMR ID, or callsign and frequency); otherwise it is skipped |
| [HearHam](https://hearham.com/repeaters) (`hearham.com/api/repeaters/v1`) | FM, DMR | world-wide, community-maintained | — | frequencies, tone, colour code, operational flag. Filtered to the country by the place text, else by a rough box |
| [Open Repeater](https://www.openrepeater.org) (`openrepeater.org/api/v1`) | FM, DMR | world-wide | **your own** free key (30 requests a day) | its own data is CC0; partner data (Irish IRTS) is not in the API. A search near a place costs 1 request, a country up to 5; cached a day |
| [RepeaterBook](https://www.repeaterbook.com) (`repeaterbook.com/api`) | FM, DMR | world-wide | **a token RepeaterBook issued to you** | see below |

Defaults per country (`countries.yaml`): Belgium Brandmeister + ON0, United Kingdom Brandmeister + RSGB, every other country Brandmeister + RadioID + HearHam. A source with a key joins automatically once you set the key; your own sources join for the countries they cover. `--sources a,b` (MCP: `sources`) chooses exactly.

**Keys** never go in the repository, a URL or a log: set `MCP_CPS_OPENREPEATER_KEY`, `MCP_CPS_REPEATERBOOK_TOKEN` (and `MCP_CPS_REPEATERBOOK_UA` for the user-agent RepeaterBook approved), or put them in `<data folder>/keys.yaml` (`openrepeater:`, `repeaterbook:`, `repeaterbook_user_agent:`; keep it `chmod 600`).

**RepeaterBook.** Its export API is open only to applications RepeaterBook approved, and a user token is bound to one approved application; mcp-cps is not one. Use this plugin only if RepeaterBook authorised your use. To keep to their published rules, the plugin sends the token in the `X-RB-App-Token` header, refuses redirects, stores nothing on disk, stops at once on HTTP 429, and credits "Data courtesy of RepeaterBook.com". Their field names are taken from their export format and were not checked against a live answer.

**One repeater, several sources.** Entries with the same mode and frequencies (within 1 kHz) and the same callsign, DMR ID or place (within 10 km) are merged. The source with the highest priority keeps its entry (your own list 100, your own sources 90 by default, ON0 and RSGB 80, Brandmeister 70, RepeaterBook 60, Open Repeater 50, RadioID 40, HearHam 30); the others fill what it lacks (location, antenna height, tone, colour code, talkgroups) and are listed under `also_in`. Entries of one source are never merged with each other.

Responses are cached in the data folder (Brandmeister 10 minutes, talkgroups 1 hour, RSGB 6 hours, RadioID, HearHam and Open Repeater a day; RepeaterBook never). We found no published terms for the Brandmeister API; if you know them, open an issue.

## Your own sources, countries and zones

All in your **repeaters folder**: `--repeaters-dir`, else `$MCP_CPS_REPEATERS`, else `<data folder>/repeaters`. Nothing there goes into mcp-cps.

- `own.yaml`: repeaters you list by hand. They win over every source.

  ```yaml
  repeaters:
    - {callsign: ON0XX, mode: FM, output_mhz: 145.6, offset_mhz: -0.6, ctcss: 79.7, locator: JO20ex, country: BE}
    - {callsign: ON0XY, mode: DMR, output_mhz: 439.1, input_mhz: 431.5, colour_code: 1, lat: 50.9, lon: 4.4,
       talkgroups: {1: [206], 2: [2061]}, country: BE}
  ```

- `sources/<name>.yaml`: any CSV or JSON list (a URL or a file), with a column map; no code needed. Fields: `callsign`, `output_mhz`/`output_hz`, `input_mhz`/`input_hz`/`offset_mhz`/`offset_hz`, `ctcss`, `lat`+`lon` or `locator`, `mode`, `colour_code`, `antenna_m`, `town`, `status`. The full format is in `plugins/userfile.py`.

  ```yaml
  url: https://example.org/repeaters.csv     # or file: lists/club.csv
  format: csv
  delimiter: ";"
  country: NL
  modes: [FM]
  credit: "Example club list"
  fields: {callsign: CALL, output_mhz: TX, input_mhz: RX, ctcss: TONE, locator: QTH, status: STATE}
  active_values: [ACTIVE]
  ```

- `countries.yaml`: add a country or change one (same shape as the built-in `data/countries.yaml`: name, DMR country codes, national talkgroup, Brandmeister masters, rough box, default sources, region file).
- `areas/<file>.json`: a region file for zones per region (`{"source", "license", "order", "regions": [{"name", "rings"}]}`), named in `countries.yaml` (`areas: <file>`). mcp-cps ships only the Belgian provinces.

A new built-in source is a module in `plugins/` with a `parse_*` on the source's own format and a test on fictional data; contributions welcome.

## Selection

- **DMR:** duplex, with a colour code. From Brandmeister: 6-digit repeater IDs of the chosen country, **seen within `max_age_days` (default 30)**; silent repeaters are listed as skipped, with their last-seen date. Other sources: their own active / operational flag.
- **FM:** outputs that are on air, with an input frequency, not receive-only. ON0's DMR/DV entries are not used: Brandmeister is the DMR reference.
- **Country:** `--country BE` (default), several with `BE,NL`, or a DMR country code. Without a location a repeater is skipped.
- **Band:** only repeaters whose output and input fit the radio's band (from its codeplug).

## Channels

- **FM:** one analog channel; rx = repeater output, tx = input, `tx_tone` = the access tone, `rx_tone` open. Name: the callsign (with the frequency when one callsign has several outputs).
- **DMR:** one digital channel per timeslot (`ON0XYZ TS1`, `ON0XYZ TS2`), the repeater's colour code, TX contact = the first static talkgroup on that slot; without one: TS1 = the national talkgroup (country code, e.g. 206), TS2 = TG 9 (local). Missing talkgroup contacts are added as `TG <n>`.
- **Existing channels are matched on frequency** (and timeslot), not on name: they are reused, never duplicated. A different colour code (DMR) or access tone (FM) is proposed as an update to that channel, visible in the diff.
- Names are at most 16 characters and unique; a taken name gets `~2`.

## Zones

One zone per area (`--zones`, MCP `zones`):

- **`regions`**: Belgian provinces (plus Brussels), or the regions of any country you give a region file. Default when every chosen country has one.
- **`rings`**: distance rings around your place (`--near`): `RPT 0-25km`, `RPT 25-50km`, `RPT 50-100km`, `RPT 100km+`. Default for other countries when you give `--near`.
- **`locator`**: one zone per 4-character Maidenhead square that holds a repeater (`RPT JO22`). Default otherwise.
- **`single`**: one zone for everything.

A repeater is in the zone of its **own area** (Belgium: from the ON0 postcode, else from its coordinates) and, with rule:

- **`coverage`** (default): of every area its **estimated range** reaches. Range = radio horizon between the repeater antenna (height from the source, default 20 m) and your radio: `portable` (1.5 m) or `mobile` (2 m, ×1.25), capped at 80 km, plus `margin_km`. A high mast in Antwerp joins Flemish Brabant; a low one does not. This is an estimate, not a coverage prediction.
- **`border`**: of every area within `border_km` (default 25) of its border.

Order in a zone: own area first, then neighbours from near to far. A channel exists once; zones only refer to it. A zone name already used on the radio gets ` RPT`. Belgian province borders: Statbel statistical sectors 2026 (CC BY 4.0), dissolved and simplified to ~150 m (`research/scripts/build_be_provinces.py`).

Per device: set `radio: mobile` for a car radio, so the HM785 gets wider zones than the HP785.

## Scan lists

A channel can be a member of several scan lists, but has exactly **one own scan list** (the one scanned when you start scanning on that channel). The import creates **one scan list per zone**, with the same order as its zone (own area first, then reachable neighbours), at most 31 channels (entry 0 of a scan list is always "Selected"). Each imported channel's **own scan list** is set to its home area's list, resolved by name when the change is applied. Channels whose home area got no list keep their current own scan list. When the radio has no free scan lists left, the lists that did not fit are reported under `scan_lists.not_applied_capacity`.

## Use

```sh
mcp-cps repeaters find --near JO20ex --radius 30            # live, stores nothing
mcp-cps repeaters find --near JO22nb --country NL            # another country (Brandmeister + RadioID + HearHam)
mcp-cps repeaters sources                                   # what is known, keys set, terms
mcp-cps init-config ~/my-radios                             # once: your private folder
mcp-cps repeaters import --backup ~/.local/share/mcp-cps/backups/<radio>/<file>.packed \
    --out ~/my-radios/profiles/repeaters-be.yaml [--rule border --border-km 25] [--radio mobile]
mcp-cps repeaters import --country NL --zones rings --near JO22nb --out ~/my-radios/profiles/repeaters-nl.yaml
```

Add `--to-config ~/my-radios` to also split the result into your channel database (`channels/repeaters-be.yaml`, `contacts/talkgroups.yaml`) and a template with the zones and scan lists (`templates/repeaters-be.yaml`); your own changes to imported channels (marked `edited`) survive the next import. Then build a radio with `mcp-cps build <radio> --config ~/my-radios` or the dashboard (decision 0006).

Or, in your MCP client: `stage_from_file <device> ~/my-radios/profiles/repeaters-be.yaml`, review the diff, approve, commit. The profile file starts with the sources and settings used; it refuses to be written inside an mcp-cps checkout. Re-run the import to refresh; repeaters that disappeared are not deleted automatically.
