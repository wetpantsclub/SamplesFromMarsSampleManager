# Samples From Mars Library Manager

An unofficial Windows app for managing your own Samples From Mars archives. It is independently maintained and includes no sample packs.

Download the portable Windows x64 ZIP from **Releases**, extract it, and double-click **Launch Samples From Mars.cmd**.

To run from source on Windows, install Python 3.10 or later with Tcl/Tk, then run **py -3 -B app.pyw**. No third-party Python packages are required.

## Install, change formats, or remove a pack

1. Choose one **Samples From Mars ZIP files location** and an existing **Target folder**. The ZIP folder and its subfolders are scanned.
2. The app scans when it opens if both folders are available. Click **Scan ZIPs** after changing a folder or to refresh. Packs already installed by the manager start checked. Click the **Keep** column to change a pack's selection, or highlight several rows and click **Toggle highlighted**. **Select all** and **Select none** cover the entire list, including packs hidden by search. Clearing an installed pack schedules its removal when you make the changes.
3. Choose the formats you want across the checked packs. Clear all format boxes to keep shared content only. The manager keeps shared audio, MIDI, and general documentation, plus local samples and documentation for selected formats. Packs with missing ZIPs can still be removed if their installed copy verifies.
4. Click **Preview changes**. The dry run shows pack actions, file counts, formats, and staging size. Check the log, then use **Make changes…** and confirm when ready.

The pack list shows file counts and sizes for all usable files in each ZIP, your current selection, and the files recorded in the installed manifest. Sizes are uncompressed. The totals below the list cover all packs, including rows hidden by search. Selected counts and sizes follow the current format choices. When an installed pack's ZIP is missing, its selected count and size reflect the files already installed.

The manager installs into **Samples From Mars - Managed** inside the chosen folder. It preserves pack folders and their internal layout. Existing copies elsewhere in the destination remain separate.

## How changes are protected

- Every managed pack has an ownership manifest with file paths, sizes, and SHA-256 hashes. The preview checks the file inventory and sizes. Installs and replacements on a local NTFS drive also record each file's Windows identity and change timestamps. Immediately before replacing or removing a pack, the manager checks that metadata and hashes any file whose cached metadata is missing or differs. Older manifests and other drive types use full hash verification. Changed or missing files, additions, and links block the operation on that pack. The activity log reports how many files used the cache and how many were hashed.
- When updating a pack, the manager leaves unchanged files in place. It extracts only new or changed files, backs up files being replaced or removed, and publishes the updated manifest after the file changes succeed. A failed update rolls back its file changes. Operations apply one pack at a time, so an error can leave earlier packs completed. Rescan to see the current state.
- If the app reports an interrupted transaction, preserve the **.sfm-txn-…** folder and the affected pack before attempting recovery. Its **operation.json** lists the affected paths. **previous** may hold the original files moved out of the pack, and **new** may hold files awaiting installation. The app stops further operations until the transaction is resolved.
- Format selection uses the archive's format folders and known preset extensions. The app preserves relative paths and includes shared assets. Preset playback and any DAW-specific sample relinking are handled in the DAW.
- The activity log and folder preferences are stored under **%LOCALAPPDATA%\Samples From Mars Library Manager**.

## Archive compatibility

The app supports packs with DAW folders, nested presets, MIDI, grooves, and loop content. The SDSV From Mars ZIP is reported and skipped because the colon in **5. Noise : Cym** is invalid on Windows and changing it could break sample references.

Run the synthetic Windows tests from this directory with **py -3 -B -m unittest -v**.

## License

Created by [wetpantsclub](https://github.com/wetpantsclub). See the [MIT License](LICENSE).
