# WILLOW in VALINOR

WILLOW can already carry an EDF and hardware through a portable project
using the optional Windows development bridge. The application also implements
the native editor and review page used by the engineering workbench client.
The VALINOR catalog, signed feed and installed desktop still need WILLOW registration.

## Build a local package

Use Windows x64, PowerShell 7.4+, Git, Python 3.12 with Tk and the CAD extra,
and the .NET 10 x64 SDK and runtime. Use a trusted VALINOR checkout with
the engineering workbench and portable project library. From the WILLOW root run

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$hostRepo = (Resolve-Path ..\VALINOR).Path
$stage = Join-Path $env:TEMP ("Willow-" + [guid]::NewGuid().ToString("N"))
.\integration\valinor\Stage-Willow.ps1 -ValinorRoot $hostRepo -Python $py -Output $stage
$bridge = Join-Path $stage WillowBridge.exe
& $bridge --probe
& $py integration\valinor\check_stage.py $stage
```

The stage script compiles against the host's storage code and launcher.
It selects tracked WILLOW package paths, local review assets and the license.
It binds a local interpreter by path and digest. The Python environment and
.NET runtime stay on this PC. Use a fresh output directory for each build.
An optional `-Source` selects a local NuGet source for offline use.
Keep the build and its machine-specific binding private.

The smoke test opens and closes two real editors, exercises synchronization,
checks project history and rejects stale tokens, corrupt data and occupied paths.
For a mixed project, build HELIX's optional portable helper in its own checkout.
Use a Python environment with both sets of dependencies for the following check.

```powershell
& $py integration\valinor\check_helix.py ..\Helix $bridge
```

## Work with saved copies

Start in a working directory where the output names are unused. Close
the source project before copying it. Keep the original after migration.

```powershell
& $py run_willow.py pack Fan.willow
& $bridge create Fan.willow Study.valinor
$project = & $bridge list Study.valinor | ConvertFrom-Json
$project.documents | Format-Table name, id, owner, sequence, willow
$fan = $project.documents[0]
& $bridge extract Study.valinor $fan.id Recovered.willow
& $py run_willow.py edit Recovered.willow
```

Make an edit and use **File → Export workspace copy** to save `Edited.willow`.
To write a second project and recover the original revision run

```powershell
$next = & $bridge revise Study.valinor $project.token $fan.id Edited.willow Updated.valinor | ConvertFrom-Json
& $bridge extract Updated.valinor $fan.id Previous.willow $next.history[-1].id
& $bridge add Updated.valinor $next.token Fan.willow Comparison.valinor
```

**Add** creates a new document ID for another design. **Revise** keeps the selected
ID and advances its sequence. Confirm the ID in the listing when filenames repeat.
The token identifies the full listed snapshot. Changed sources require a new listing.
An earlier revision can be extracted by ID. Only WILLOW-owned workspaces can be revised.
The host codec verifies all chunks on read and reopens the newly staged file before publication.

## Host registration checklist

| Field | Proposed value |
| --- | --- |
| ID and release | `willow`, `0.1.0` |
| Native document | `willow-workspace/1`, editable, extension `.willow`, maximum 193 MiB |
| Entry point | `WillowBridge.exe` with `--probe` and `--standalone` |
| Hosted editor | Pinned local Python with `-I -B -u linked.py --workbench` |
| Read-only review | `view/index.html` with `restore`, `snapshot` and `freeze` |
| Working files | `input.willow`, `update-<request>.willow` and lower-case SHA-256 |
| HELIX transfer | Parametric EDF JSON in schema 4 or 5, 8 KiB maximum |

1. Add the app ID, supported format, size and extension to the host catalog,
   engineering workbench registry, package allowlist and file picker. Use the
   host packager to supply its private runtime and sign the development feed.
2. Open a fresh per-document working directory. Send sequential JSON lines
   with `id`, `action`, display `name` and the optional `sha256`. For a new document
   send **open** without a digest and then **sync**. For an existing document
   supply verified input bytes and the digest. Keep control lines within 16 KiB.
3. Use **poll** to observe dirty state, save and close intents. A new summary
   identifies an immutable update. Verify the file, document ID and current
   sequence before recording it. Send **ack** with its digest only after acceptance.
   Acknowledgement covers the working copy. The host still owns disk saves.
4. On close, use **freeze**, acknowledge any update, then **resume** on cancellation
   or **quit** and close stdin. Keep rejected files for recovery. Confirm the review,
   external editor focus, multiple documents, crash recovery and offline restart
   in an installed signed feed before distribution.
5. For HELIX, export a verified snapshot with `run_willow.py helix Fan.willow Fan.json`
   or run the staged `linked.py --helix` in a fresh directory with `input.willow`
   to produce `edf.json`. Include the matching reader from HELIX's
   `propulsion/willow/willow_cad` in the staged **HELIX package**. The host staging
   list reviewed during migration omitted that directory. Bind transfer receipts to the
   source document, its digest and the receiving aircraft. Require explicit adoption
   in HELIX. A later edit must leave the installed revision and placement intact.

## Data boundaries

A workspace contains the ASCII header `WILLOW/1` and a newline, a four-byte
little-endian EDF length, native JSON bytes and hardware-library JSON bytes.
The final 32 bytes contain SHA-256 over all preceding bytes. The independent
8 KiB EDF and 192 MiB library limits still apply. The design revision and
the whole-workspace digest identify different things. A new bench record
changes the workspace while the installed EDF can stay unchanged.

Open only trusted CAD and project files. Checksums detect changes and do
not establish authorship. Supplier STEP stays embedded until the user requests
a preview. Saved runs retain their source identifiers. Original CSV evidence,
other suite applications, host geometry bindings, external catalogs and personal
material files are outside the workspace. WHISPER, ANVIL and operating-map
transfers remain explicit file exports.
