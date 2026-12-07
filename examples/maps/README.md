# The example map pack

A complete pack with one new screen, the Workshop, built with `tools/mapmaker.py`. Every field and statement it uses
is explained in [docs/CONTENT.md](../../docs/CONTENT.md) ("Maps", "Building a screen", "Map scripts").

```
layout.toml                                   the screen's layout: floor, props, the door, the keeper's spot
example.workshop/pack.toml                    the pack
example.workshop/items/cog/                   the pack's own item, the Brass Cog (item.toml, a synthetic icon.tim)
example.workshop/maps/workshop/screen.map     built by mapmaker from layout.toml
example.workshop/maps/workshop/screen.tfs     built by mapmaker from layout.toml (procedural circuit-board art)
example.workshop/maps/workshop/map.toml       mapmaker's skeleton, filled in by hand
example.workshop/maps/workshop/script.txt     mapmaker's stub, filled in by hand
```

**To play it,** copy `example.workshop/` into `<game folder>/mods/packs/`. In the village where the game starts
(Native Forest, `stock:map/MAYO03`), walk south off the clearing's bottom edge, a little west of its middle (the
door is collision rows 71-72, columns 43-52). The door works with the Hidden Glade, the Abandoned Factory and the
Black Market on or off.

**What it shows:**
- a door added to a stock screen (`[[entrance]]` on MAYO03's empty warp slot 5) and the way back (`[[exit]]`);
- a `[[character]]`, the keeper, a stock Guardromon standing on the layout's spot (record 0);
- his talk (`section talk 5`): a `say`, then a `choice` of three rows:
  - Open the shop: `shop stall`, the screen's `[[shop]]`, which sells meat at its own price, med.recovery at 400 and
    the pack's cog at 150. A pack shop buys back at half the item's own price (med.recovery's is 500, the cog's 200),
    so no set price is below that: `content_check` warns about one that is, as it lets a player buy and sell for bits;
  - Spare any bits?: a one-time gift. `if flag workshop_tip` (a pack flag, named by being used) says he gave already;
    else `if money < 100`, then `give money 100` and `set flag workshop_tip`, so asking again pays nothing;
  - Play a tune: `music 12`. Triangle at the choice runs this one, the last;
- two `[[chest]]`s, one holding a stock item (med.recovery) and one the pack's cog;
- a `[[pickup]]`, an MP Floppy that lies there until it is picked up (`once`);
- a `[save]`: a card saved here puts the player back in the village, at the door.

**To change it,** edit `layout.toml` and build again from the repository's root:

```
python tools/mapmaker.py build examples/maps/layout.toml examples/maps/example.workshop/maps/workshop
```

The build writes `screen.map` and `screen.tfs` again and keeps `map.toml` and `script.txt`, so your edits to them
stay. If you move the door or add an arrival, fix `map.toml`'s `[[arrival]]`s by hand (the build warns). Before
installing, check the folder the way the game will load it:

```
content_check check examples/maps
```

It must print `0 problem(s)`. The chests, the pickup and the keeper must stand on floor: `content_check` refuses a
chest whose walls or opening cell are not floor, and names the cell.

**What is not game data.** `screen.map` and `screen.tfs` are the tool's own output, drawn from `layout.toml` alone,
and the cog's icon is a 16 x 16 picture made for this pack. Every Digimon and stock item is named by its key, so the
pack ships none of the game's files.

`tools/verify_maps.py example` installs this folder unchanged and plays it in the game: in by the door, both chests,
the pickup, the cog bought, the choice's rows and out by the exit.
