# WILLOW

WILLOW is a standalone electric ducted fan workbench. Start with the 90 mm
Powerfun PF-EDF-AM02, edit the geometry and installation, compare supplier
parts, or review measured bench runs. The drawing-based baseline uses a
90.2 mm rotor, 12 blades, 1450 KV and 6S.

## Start on Windows

Use 64-bit Python 3.12 with Tk. From this checkout run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[cad,test]"
.\.venv\Scripts\python.exe run_willow.py
```

For native SolidWorks automation, also install the `solidworks` extra.
The standalone editor uses VTK and OpenGL. Set `$env:WILLOW_RENDERER = 'software'`
for CPU rendering. The staged VALINOR editor uses software rendering by default
and accepts `$env:WILLOW_RENDERER = 'opengl'` to select VTK.

![WILLOW impeller dimensions in the CAD workbench](propulsion/willow/docs/workbench.png)

## Save and exchange

| File | Contents | How to use it |
| --- | --- | --- |
| `.json` | One EDF, ducts, optional equipment and assigned masses | **Save** in the standalone editor. Open the parametric JSON in HELIX to review and install it. |
| `.willowlib` | Hardware, supplier geometry, studies and run records | **Hardware → Save library** |
| `.willow` | The design and hardware library together | **File → Export workspace copy**. Use a new filename, then **Open workspace** to resume. |
| `.skyfall` | Original shared suite file | Select the SKYFALL filter in **Open workspace** to copy only the saved WILLOW data. Keep the original. |
| `.valinor` | Portable project with independent document revisions | Use the [development bridge](integration/valinor/README.md). Catalog installation still needs a host update. |

Exporting a workspace copy leaves the current save destination unchanged.
Keep original measurement CSVs and external evidence alongside the project.
CAD fit estimates and synthetic checks do not qualify hardware for flight.

### Command line

The first four commands use only Python's standard library. Choose unused output paths.

```powershell
python run_willow.py pack Fan.willow
python run_willow.py inspect Fan.willow
python run_willow.py helix Fan.willow Fan.json
python run_willow.py import-skyfall Aircraft.skyfall Recovered.willow
python run_willow.py edit Fan.willow
python run_willow.py export Fan.willow Impeller.step --part Impeller
python -m pytest -q
```

Add `--design Fan.json --library Parts.willowlib` to `pack` to combine existing files.
Use `design` or `library` to extract either file. The installed `willow` command
accepts the same subcommands. FOUNDRY is optional. An importable standalone
FOUNDRY checkout supplies the `skyfall.foundry_*` modules for live catalog
selection. Pinned assignments and manual mass overrides work offline.

See the [engineering guide](propulsion/willow/README.md), [migration audit](docs/MIGRATION.md)
and [VALINOR integration guide](integration/valinor/README.md).
