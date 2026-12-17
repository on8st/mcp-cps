# Your radios, your data

mcp-dmr is a tool. **Your radio configuration is yours** and never belongs in this repository or in a fork of it.

## What counts as your data

| Kind | Examples | Sensitivity |
|---|---|---|
| Backups and raw images | `*.packed`, plain images | high: serial number, radio ID, key tables |
| Device-specific values (layer 4) | radio name, DMR radio ID, IP addresses | personal |
| Shared configuration (layer 3) | channels, frequencies, zones, contacts | personal; contacts hold **other people's** names and DMR IDs |
| Working data | profiles, staged changes, journal, device list | personal |

## Where it lives

- **mcp-dmr's data folder**, `~/.local/share/mcp-dmr` (mode 0700, files 0600; override with `MCP_DMR_DATA`; an existing `~/.local/share/hytera-mcp` from before the rename keeps being used): backups made before every write, the device list, staged changes, profiles. Backups are never overwritten.
- **Your own private folder or repository** for the configuration you want to manage and version. Create one with:

```sh
mcp-dmr init-config ~/my-radios
```

```
my-radios/                  private, yours
  profiles/example.yaml     layer 3: channels, contacts, zones (can go to several radios)
  devices/example.yaml      layer 4: one file per physical radio (name, DMR ID, which profiles)
  .gitignore                *.packed, *.plain: backups stay out of git
  README.md
```

`init-config` refuses to create this inside an mcp-dmr checkout, and never overwrites files. It does not create a GitHub repository: if you want one, create it yourself and keep it **private**.

## Working with it

1. Read your radio (`read_configuration`); a backup is made automatically.
2. Export it as a starting point: `export_codeplug <device> ~/my-radios/profiles/home.yaml yaml`.
3. Edit the YAML. Only fields the [support matrix](support-matrix.md) marks *write* are applied; the rest stays as it is on the radio.
4. `stage_from_file <device> ~/my-radios/profiles/home.yaml`, look at the diff, approve it, commit.
5. Commit the YAML change in your private repository: your radio's history becomes a readable git log.

Shared fields marked *per-device* in the matrix (such as power, scan list, RX group on a channel) are not copied from a profile; device-specific values (layer 4) never are. Change those per radio with `stage_changes` (section `general`).

## Coming: channel database, templates and one build per radio

The next step splits a profile into a vendor-neutral channel database (`channels/`, `contacts/`), templates that pick
channels and settings, and `devices/`; `mcp-dmr build` merges them per radio, keeps only what that model can write
with evidence, and reports the rest. Design: [decision 0005](decisions/0005-user-configuration.md).

## If you want backups in git

Encrypt them first (for example with [`age`](https://age-encryption.org/)) and keep the key elsewhere. A plain backup in any repository, private or not, exposes your serial number and keys.

## When you use an AI agent

Everything an MCP tool returns (channel names, frequencies, contacts) is sent to the language model you use. The tools never return encryption keys or serial numbers. The agent rules (`AGENTS.md` §2) tell agents to keep your configuration out of this repository and never to publish it.

## When you contribute

Share only a fingerprint (`mcp-dmr fingerprint`) and field evidence (record type, offset, old and new value of a spare channel). Use fictional values in examples and tests. `tests/test_no_private_data.py` fails if a radio image is ever added to the repository.
