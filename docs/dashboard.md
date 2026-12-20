# The dashboard

The dashboard is the everyday way to use mcp-cps. It is a web page on your own machine (127.0.0.1) over your
configuration folder. You set channels, zones, scan lists, contacts and settings once. Each radio gets what it can
hold, and nothing is written until you hold the write button.

Start it from your AI assistant (the MCP tool `dashboard_start`, with your configuration folder), or make a folder
first with `mcp-cps init-config ~/my-radios`.

The screenshots below use fictional data: a demo HP785 called "portable", a radio with DMR ID 1, and demo repeaters
ON0XA to ON0XD.

## The tabs

| Tab | What you do there |
|---|---|
| **Channels** | Your own channels, and channels from repeater lists (sub-tab *From repeaters*). |
| **Zones** | Which zone goes to which radio. |
| **Scan lists** | One scan list per zone, made for you, plus your own lists. |
| **Contacts** | Talkgroups and private calls, and which radios get them. |
| **Radios** | Settings on four levels, reading a radio, and writing to it. |
| **Backup / restore** | Copies of every radio, earlier versions of your configuration, and loading a radio file. |

When a radio has changes waiting, a strip under the tabs says so on every tab. **Review and write** opens what
would change.

## Radios

![A radio: read it, see what differs, write the changes](img/dashboard/radio.png)

Pick a radio on the left. The page shows:
- its status (*Up to date*, or *N changes ready*);
- **Read radio**: reads the radio again. Every read keeps a copy under Backup / restore;
- **Last read**: the time of the last read, and the settings where the radio differs from your configuration.
  Each difference has **Take the radio's value**, which stores the radio's value as this radio's own setting.

Settings live on levels: *Common to all radios*, a family (for example Hytera HP785 and HM785), a model, and one
radio. A lower level overrides a higher one, and a tag on each setting says where its value comes from.

![Model settings by category](img/dashboard/model-settings.png)

A model's settings come in categories: General, Display and lights, Keys, Sound, Menu, GPS and accessories,
Digital, Emergency. Some settings belong together:
- **needs X = on**: the vendor's software greys this setting out until X has that value.
- **unlocks N**: N other settings wait for this one.
- **linked: N**: the vendor's software changes N other settings along with this one; hover to see which.

Where both settings are on the same page, the dependent one is indented under its master and greyed out while the
master is off. A master that mcp-cps cannot read or write yet heads its group as *not mapped yet*: set it in
the vendor software; the settings under it wait for it.

## Writing to a radio

![What goes into a radio](img/dashboard/write.png)

**Write N changes to portable…** (or **What goes into portable…** when there is nothing to write) opens the
write view:
- what the radio gets: which levels, which repeater lists and which channel sets;
- the list of changes.

![The exact change, then hold to write](img/dashboard/diff.png)

**Show what changes** lists every change. **Hold to write** writes only while you keep the button pressed. Each
write keeps a copy of the radio from before the write, so one click undoes it.

## Channels

Your own channels sit in sets (for example "portable-radio"). The sub-tab **From repeaters** finds repeaters near
a locator or coordinates and adds them to a repeater list. Imported channels can be edited or deleted like your own.

![Repeaters near a point](img/dashboard/repeaters.png)

## Zones, scan lists and contacts

These three tabs work the same way: a table with one row per item and one column per radio. An item goes to every
radio that has its layer. Untick a box only for the one radio that must differ. That makes an exception for that
radio (it is stored in the radio's own layer), and the item itself stays common. On the next write, the radio
loses that item.

![Zones × radios: a zone left out of one radio](img/dashboard/zones.png)

- **Zones**: leaving a zone out also leaves out its scan list and roam list of the same name.
- **Scan lists**: every zone can have a scan list with the same channels (*scan list = this zone*). Make your own
  list only when a scan must differ from a zone (at most 31 channels). A list can name priority channel 1 and 2 (the selected channel or one of
  its channels). They are kept in your configuration; no driver writes them to a radio yet, and the write view
  lists them under *Not written to this radio*.

![Scan lists](img/dashboard/scan-lists.png)

- **Contacts**: a radio always gets the contacts its channels transmit to (*its channels*; these cannot be left
  out). Tick **Every radio** to put a contact on every DMR radio as well; you can then leave it out of one radio.

![Contacts × radios](img/dashboard/contacts.png)

## Backup / restore

![Backup and restore](img/dashboard/backup.png)

- **Per radio**: every read and every write keeps a copy. **Save copy…** downloads it. **Put back…** shows what
  would change, then writes it with the hold.
- **Your configuration**: earlier versions of the files in your configuration folder. Putting one back keeps the
  current file as a version too.
- **Load a Hytera radio file**: a radio file from another computer becomes a set of channels, zones, scan lists
  and contacts that you switch on per radio. Nothing is written to a radio.

## Language

The new tabs are in English for now. The older parts of the page also have Dutch.
