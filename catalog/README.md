# catalog/

`items.lua` is the Palm6 item catalog in its engine-neutral home (FiveM cut, phase 2: `docs/GTA6-FIVEM-CUT-PREP.md`). The GTA VI lab reads it from here (`tools/gta6/city.py`).

This folder is outside `resources/`, so the FiveM deploy, which mirrors only `resources/[custom]/`, never uploads it.

Until phase 4 removes the FiveM override layer, the live FiveM server and `tools/patch-ox-items.sh` still read `resources/[custom]/[config_overrides]/ox_inventory_overrides/data/items.lua`. While both files exist they must be byte-identical. `tools/gta6/check_lab_sources.py` enforces that on every lab build. Edit both together, or edit this one and copy it over.
