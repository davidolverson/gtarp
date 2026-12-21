"""Guard for the GTA VI lab, run by labrun.sh before every build (FiveM cut, phase 2).

Fails (exit 1) when:
  1. any lab source under tools/gta6 (generators, city.lua, labrun.sh) refers to the FiveM
     override layer ([config_overrides] or ox_inventory_overrides): the lab must not read it;
  2. catalog/items.lua is missing;
  3. the FiveM copy of the catalog still exists and differs from catalog/items.lua (drift,
     until phase 4 removes it).
Run from the repo root: python -I tools/gta6/check_lab_sources.py
"""
from pathlib import Path
import sys

FORBIDDEN = ('[config_overrides]', 'ox_inventory_overrides')
ME = Path(__file__).resolve()
lab = Path('tools/gta6')
sources = sorted(list(lab.glob('*.py')) + list(lab.glob('*.lua')) + list((lab / 'windows').glob('*.sh')))
bad = []
for f in sources:
    if f.resolve() == ME:
        continue
    for n, line in enumerate(f.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
        if any(word in line for word in FORBIDDEN):
            bad.append(f'{f.as_posix()}:{n}: {line.strip()[:120]}')

catalog = Path('catalog/items.lua')
fivem = Path('resources/[custom]/[config_overrides]/ox_inventory_overrides/data/items.lua')
if not catalog.is_file():
    bad.append('catalog/items.lua is missing')
elif fivem.is_file() and fivem.read_bytes() != catalog.read_bytes():
    bad.append(f'{fivem.as_posix()} differs from catalog/items.lua (keep them byte-identical until phase 4)')

if bad:
    print('LAB_SOURCES_FAIL the GTA VI lab must not read the FiveM override layer:')
    for b in bad:
        print('  ' + b)
    sys.exit(1)
print(f'LAB_SOURCES_OK {len(sources) - 1} lab sources clean; catalog/items.lua'
      + (' identical to the FiveM copy' if fivem.is_file() else ' (FiveM copy removed)'))
