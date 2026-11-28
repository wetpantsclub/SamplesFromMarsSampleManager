# Samples From Mars Library Manager

An unofficial Windows app for managing your own Samples From Mars archives. It is independently maintained and includes no sample packs.

## Download for Windows x64

**[Download the portable Windows x64 ZIP](https://github.com/wetpantsclub/SamplesFromMarsSampleManager/releases/download/v1.0.0/Samples.From.Mars.Library.Manager.-.Windows.x64.zip)** · [View all releases](https://github.com/wetpantsclub/SamplesFromMarsSampleManager/releases)

### 1. Unpack and open the app

1. Open **Downloads** in Windows File Explorer.
2. Right-click the downloaded app ZIP and choose **Extract All…**, then **Extract**.
3. Open the extracted **Samples From Mars Library Manager** folder and double-click **Launch Samples From Mars.cmd**. If Windows hides file extensions, it may appear as **Launch Samples From Mars**.

The download includes Python. Keep the launcher next to the **app** and **runtime** folders. The Python ZIP inside **runtime** stays zipped.

### 2. Put your sample-pack ZIPs in one folder

In File Explorer, create a folder named **Samples From Mars ZIPs**, for example in **Documents**. Copy the original ZIPs you downloaded from Samples From Mars into that folder. **Leave the sample-pack ZIPs zipped.** The manager will extract the files for the packs you choose. Create a separate folder named **My Sample Library** for the installed files.

Example folder layout

~~~text
Documents
├── Samples From Mars ZIPs         ← original pack downloads
│   ├── 101_from_mars.zip
│   ├── 808-from-mars.zip
│   └── junos_from_mars.zip
└── My Sample Library              ← where the app installs your choices
~~~

### 3. Scan and install your first pack

1. In the app, click **Browse…** next to **Samples From Mars ZIP files location** and select the **Samples From Mars ZIPs** folder. Select the folder itself.
2. Click **Browse…** next to **Target folder** and select **My Sample Library**.
3. Click **Scan ZIPs**. In the pack list, click the **Keep** column next to a pack you want. Under **Preset and DAW formats**, check the formats you use, such as **Ableton Live**. Leave all formats unchecked for shared audio, MIDI, and general documentation only.
4. Click **Preview changes** and review the plan. When it looks right, click **Make changes…** and confirm.
5. After installation, open **My Sample Library → Samples From Mars - Managed** to find the installed packs. Browse to this folder from your DAW to use the files.

**After scanning.** The ZIP and target folders appear at the top. Check a DAW format and use the **Keep** column to choose packs.

![The app after scanning, with both folders set, Ableton Live selected, and two packs checked.](screenshot-setup.png)

**Before applying changes.** Review the file counts in the preview log. **Make changes…** is enabled once the preview is ready.

![A dry-run preview showing one pack to install and the Make changes button enabled.](screenshot-preview.png)

Both screenshots use demo files.

### Change your choices later

The app scans on startup when both saved folders are available. Use **Scan ZIPs** to refresh after adding more archives. Installed packs start checked. To remove one, clear its **Keep** checkmark, preview the changes, and confirm. **Select all** and **Select none** cover the full list, including rows hidden by search.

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

## Run from source

Install Python 3.10 or later with Tcl/Tk on Windows, then run **py -3 -B app.pyw** in the repository folder. No third-party Python packages are required. Run the synthetic Windows tests with **py -3 -B -m unittest -v**.

## License

Created by [wetpantsclub](https://github.com/wetpantsclub). See the [MIT License](LICENSE).
