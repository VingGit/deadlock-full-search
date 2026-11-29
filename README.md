# Deadlock Full Search

Makes the native English item shop search match text from item tooltips: descriptions, statistics, signed percentages, cooldowns, durations, prices, Active/Passive headings, status effects and upgrade relationships. It changes only existing item `_search` localization entries, preserving Valve's aliases and leaving item names and other entries intact.

No DLLs, executable changes, Panorama scripts, mod loader or third-party Python packages. Requires Python 3.10+ and an English Deadlock client. Close the game before installing or restoring. Valve can change or restrict client modifications; use at your own discretion.

## Install (Windows)

1. Clone or extract this repository anywhere outside the game directory.
2. Close Deadlock and double-click `setup.bat` (or run `py -3 searchmod.py setup` and `py -3 searchmod.py install`).
3. Accept the default Steam path, or paste the full path to `citadel_gc_mod_names_english.txt` or the Deadlock installation directory. Steam → Deadlock → Manage → Browse local files opens the latter.
4. Launch the game and test the shop search.

The setup saves the path in `config.local.json` (ignored by Git). The installer generates its output from your actual local localization file and the bundled API snapshot. It creates `citadel_gc_mod_names_english_backup.txt` beside the original. It does not replace the game file with the repository's entire localization file, so local non-search text and newer entries survive.

The standard localization path relative to the installation directory is:

```text
game/citadel/resource/localization/citadel_gc_mod_names/citadel_gc_mod_names_english.txt
```

### Manual installation (no Python)

Open [`dist/citadel_gc_mod_names_english.txt`](dist/citadel_gc_mod_names_english.txt). Use the raw/download file option on GitHub (not the displayed HTML). Close the game, rename the original to `citadel_gc_mod_names_english_backup.txt`, then copy the downloaded replacement to the same folder using the original filename. Do not overwrite an existing backup. This replaces the whole localization file, so use only when the file matches your game version. The scripted installation is safer for newer game versions or other localization mods.

## Update or uninstall

After pulling the newest repository version (`git pull`), close the game and run `update.bat`, or:

```powershell
py -3 searchmod.py install
```

Repeated installs use the saved baseline rather than appending more text. If Steam updates the original file and it differs from both the backup and the known upstream snapshot, the installer refuses to overwrite it automatically. After confirming that Steam supplied a clean original, run `py -3 searchmod.py install --new-baseline`. The previous backup is archived with a short SHA-256 suffix and the new clean original becomes the backup. If the file contains previous manual search edits, restore a clean original before the first installation to avoid indexing stale text. Do not use `--new-baseline` on a previously expanded file.

To uninstall, double-click `restore.bat` or run `py -3 searchmod.py restore`. The backup is retained. If the file has been independently changed, the script refuses to overwrite it; Steam's Verify integrity option can recover the current official version. Do not restore an outdated backup after a game update without checking it.

## Development

```powershell
py -3 searchmod.py build       # regenerate from bundled sources, offline
py -3 searchmod.py refresh     # download current API + upstream localization, rebuild
py -3 searchmod.py install --dry-run
py -3 -m unittest discover -s tests -v
```

On Linux/macOS, substitute `python3` for `py -3`. `refresh` modifies repository snapshots only; it does not install anything in the game. It retrieves both sources, validates the response, compares API records by content (not a timestamp or an assumed version field), and leaves unchanged files alone. No separate dependency installation is needed.

## GitHub automation

Push the entire folder, including `.github`, to the default branch of a new GitHub repository. The included workflow checks for updates every Monday at **06:17 UTC** and can also be started manually from Actions → Weekly search data refresh → Run workflow. It tests, downloads both sources, regenerates, tests again and commits only actual changes to `data/` and `dist/`. No personal access token or secrets are needed: the workflow requests `contents: write` for GitHub's built-in token. The repository must allow Actions and bot pushes to the default branch; branch protection or organization policy can prevent this. Public repositories with no activity for 60 days may have scheduled workflows disabled by GitHub. The workflow does not update the copy on your computer; pull and reinstall when desired.

## Data and coverage

- [`data/all items.json`](data/all%20items.json): complete API snapshot supplied for the initial build (includes abilities and weapons; only upgrade records are used).
- [`data/citadel_gc_mod_names_english.txt`](data/citadel_gc_mod_names_english.txt): baseline localization. Initial copy is the supplied file with the temporary `banana` search alias removed. Refresh downloads the current upstream baseline, not the previously generated output.
- [`dist/citadel_gc_mod_names_english.txt`](dist/citadel_gc_mod_names_english.txt): ready-to-copy generated replacement.
- [`dist/coverage.json`](dist/coverage.json): matching identifiers, unmatched search keys, shopable items with no existing `_search` entry, and unresolved property references.

Matching uses the exact internal `class_name`, never display-name guesses. The generator follows tooltip section manifests, includes localized descriptions and status labels, formats base numerical values with their signs and units, and derives reverse upgrade relationships. It skips disabled/zero properties and internal values not identified as displayable by the API. Existing unmatched keys remain unchanged. It does not create missing `_search` keys, including Street Brawl entries without them, because the game behavior for new keys has not been tested. Generic English headings are supplied by the generator. Base values are indexed; hero-dependent values, temporary effects, corrupted variants, discounts, icons and text not supplied by the API are not reconstructed. The API can lag the client, and game formatting may differ in edge cases. No exact renderer parity is claimed.

Initial snapshot: 782 API records, 250 upgrade records; 172 existing item search entries expanded, 2 unmatched (`upgrade_stackingdamageproc`, `upgrade_building_buster`), 17 shopable records lacking search keys. The missing entries may be due to differing game versions or game modes. The report lists them explicitly. The output was tested offline against the supplied snapshot, not inside the game or on a live Actions runner.

## Sources and attribution

- [Deadlock API](https://api.deadlock-api.com/v1/assets/items/) — item records.
- [SteamTracking/GameTracking-Deadlock](https://github.com/SteamTracking/GameTracking-Deadlock) — upstream localization baseline used by scheduled refreshes.
- [crtGhoul/deadlock-build-guide](https://github.com/crtGhoul/deadlock-build-guide/blob/main/scripts/gen-itemtooltips.py) — implementation reference for the API tooltip schema. The generator is independently implemented; the reference script is not bundled.

Game assets, text and API data remain subject to their respective owners' rights and terms. Check redistribution permissions before making a repository containing these snapshots public. No license for third-party data is implied.
