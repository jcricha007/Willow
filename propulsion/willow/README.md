# WILLOW parametric EDF workbench

[Build plan, audit findings and verification record](BUILD_PLAN.md)

WILLOW opens with the Powerfun PF-EDF-AM02, the 90 mm, 12-blade, 1450 KV, 6S
EDF sold as ASIN B07MVV5L5N. **New** and `python -m willow_cad sample` use
the same preset. The housing outlet is Z = 0 mm, and positive Z points toward
the intake. [Product listing](https://www.amazon.com/dp/B07MVV5L5N) ·
[Assembly and motor drawings](https://i.ebayimg.com/images/g/x0sAAOSwAy9dFslJ/s-l1200.jpg)

## Independent cycle check

In Bench > Analyze duty cycle, select the reference run, enter the actual
hold sequence and choose Compare trace. Supply the original curve CSV and
a separate logger CSV with this header.

```csv
end_s,throttle_pct,mean_current_a,mean_power_w,mean_thrust_n,end_pack_c
```

Use time-weighted interval means starting at time zero and the measured pack
temperature at each interval end. Average instantaneous power directly.
Split intervals at throttle changes. Include every hold boundary and stop
at the cycle end. Match hardware, initial pack temperature and test airspeed
to the prediction. The report records instrument and unit IDs, source hashes,
per-hold errors and integrated differences. It sets no acceptance thresholds.

## Supplier checks

Choose Hardware > Supplier checks. Three Mini Fan evo motor combinations
carry manufacturer dimensions and a published operating point each.

| Source | Cells | Voltage | Current | Published power | Thrust | Mass without ring |
| --- | --- | --- | --- | --- | --- | --- |
| [HET 2W20](https://shop.wemotec.com/Mini-Fan-evo-ducted-fan-unit-HET2W20-completely-assembled-precision-balanced-and-harmonically-tuned) | 4S | 14.8 V | 55.5 A | 822 W | 1.35 kp | 155 g |
| [HET 2W22](https://shop.wemotec.com/Mini-Fan-evo-ducted-fan-unit-HET2W22-completely-assembled-precision-balanced-and-harmonically-tuned) | 4S | 14.8 V | 45.5 A | 673 W | 11.8 N | 164 g |
| [HET 2W23](https://shop.wemotec.com/Mini-Fan-evo-ducted-fan-unit-HET2W23-completely-assembled-precision-balanced-and-harmonically-tuned) | 5S | 18.5 V | 60 A | Unreported | 1.56 kp | 167 g |

These sources give a 69 mm bore, 72 mm OD, 60 mm housing without the inlet
ring and nine blades. Each optional study uses a 68 mm rotor, 0.5 mm radial
gap and 16 mm axial inlet segment as assumptions. Other features inherit
the existing fixture, including the motor envelope and mounting pattern.
The sources do not establish exact geometry, materials or mass distribution.
The Powerfun default and previously saved libraries stay unchanged.

To compare a static point, choose a saved run, confirm the actual setup,
select a recorded throttle and supply its original CSV. Check the motor,
pack and inlet against the source. WeMoTec reports 3.7 V per cell at 21 °C,
50 m ASL and standard pressure with a 6 mm radius inlet lip. Reports use
9.80665 N per kp and keep published values separate from measured data.
No missing RPM, throttle, wattage or full curve is inferred.

Create an inspection CSV from the active design. Fill in measured values,
absolute bilateral tolerances and instrument IDs for the rows you inspected.
Use millimetres except for blade count, which needs a zero tolerance.
Leave the remaining entries empty. Check the completed CSV, enter the unit
ID and measurement date, then save a new JSON report. Retain the CSV for
its SHA-256 digest. The radial gap assumes concentric parts and excludes
runout, thermal growth and deflection. A dimensional comparison alone
cannot qualify a rotating assembly.

## Internal flow screening in WHISPER

Choose File > WHISPER internal passage. WILLOW writes a small SI profile
derived from the active design, including the intake, nominal hub and rotor
span, exhaust and thrust tube. In a WHISPER environment with NumPy, SciPy
and meshio installed, an illustrative command is

```powershell
python -m whisper.willow_flow passage.json flow-run --flow 0.08 --rise 300 --rpm 18000 --density 1.2
```

Supply volumetric flow in m³/s, total pressure rise in Pa, rotor speed in
RPM and density in kg/m³ at the same operating point. Use a new folder.
WHISPER builds a meridional mesh and solves the axisymmetric potential
equation with prescribed uniform inlet flux, constant outlet potential and
slip walls. Open passage.vtu in ParaView. The report includes volumetric
flux balance and residuals. Increase --radial to check spatial sensitivity.

The idealization uses a constant hub, conical wall segments, zero absolute
swirl and an imposed total pressure ramp through the rotor region. RPM
sets rotating-frame velocities, blade passing frequency and ideal torque.
It does not determine the pressure rise or mass flow. Use at low Mach
numbers only. The model omits viscous loss, blade loading, wakes, stators
and compressibility. Blade-resolved rotating CFD remains separate.

## Engineering transfers

File > ANVIL and WHISPER component exports one solid in millimetres at the
EDF datum. Select a mesh size and a parent directory. Supply `component.step`
and `anvil.json` to ANVIL. Review mesh resolution, materials, restraints and
loads there. WHISPER can read the STEP for external flow. Align the flow with
the intended axis before meshing. The shell is a solid obstacle. Internal
flow, rotor forcing and installation transforms are outside this transfer.
`transfer.json` records file hashes and duct end bores and stations in metres.

In Bench choose compatible installed single-engine measurements at different
true airspeeds, then REDPOINT map. Supply a common recorded throttle, altitude,
thrust reduction and the original CSV files. Import the new JSON as an operating
map. A static run covers zero airspeed only. Zero liquid fuel flow says nothing
about electric endurance. The user confirms installation losses and test conditions.

For an isolated smoke test, run `python tests/check_consumer.py generate NEW_FOLDER`
in the WILLOW environment. Repeat with `whisper`, `anvil` and `redpoint`
in place of `generate` using each app's source environment and the same absolute
folder. The script uses a stock shaft and synthetic data.

## Workbench appearance

![WILLOW desktop with the Powerfun assembly](docs/workbench.png)

WILLOW opens in **Light** mode with white panels, hunter green controls and
black CAD. Select [**Dark**](docs/workbench-dark.png) on the toolbar for white
CAD against a deep green background. Both shaded and wireframe views follow
the theme. Outlines mark selected parts.

Switching themes keeps the camera, selection, uncommitted edits and undo
history in place. The choice lasts for the window session. Project files,
STEP part colors and native SolidWorks features stay the same.

## Drawing dimensions

| Feature | Default geometry in mm |
| --- | --- |
| Intake ring | Ø112.0 at the lip |
| Housing | Ø98.0 at the cylindrical bands, 81.1 from the outlet plane to the front of the lip |
| Overall axial length | 116.4 from the rear shaft tip to the front spinner screw |
| Impeller | Ø90.2 across the tips of 12 blades |
| Mounting flanges | 114.2 across the outer tips, 104.0 between the two rows of slot centers |
| Mounting slots | Three per flange, each 3.5 wide by 5.8 long. Axial pitch is 11.0. The middle slot is 34.3 forward of the outlet. Each flange is 42.3 long. |
| Motor case | Ø35.2 on the motor detail. The installed view labels the motor outline Ø35.3. The solid follows the motor detail. |
| Motor length | From the rear shoulder, 59.0 to the front mounting face and 80.7 to the forward shaft tip. The short rear shaft projects beyond that shoulder. |
| Motor ends | Four M3 holes on a Ø25 front bolt circle, a Ø30 front face, and three M2.5 holes at the rear. The stepped shaft has Ø5 and Ø6 sections. |

The base STEP contains eight named solids. The housing includes the rear stator,
mounting flanges and lead exit. The inlet ring, motor case, vented motor end
bell, shaft, impeller, spinner and screw are separate parts. The editor draws
the same solids that it exports.

Use this model to compare the rigid packaging dimensions above. Blade sweep
and section, stator shape, bellmouth curvature, wall thickness, running clearance,
vent contours and the split of front and rear overhang were reconstructed from
the views. Motor holes use plain cylindrical representations of the threads.
The rear three-hole pitch circle is estimated. Flexible leads are excluded
from the rigid envelope. Verifying these details requires supplier CAD or
measurements of the physical unit.

## Materials and mass

Use **File → Materials and mass** on a parametric EDF. Choose a sourced
FOUNDRY density or enter an individual mass in grams. An override takes
precedence. Leave both blank to clear an assignment. Apply saves the inputs
in the design, including the density, material ID, revision and digest.
Reopening requires no installed catalog. Mass inputs follow undo and redo.

The estimate uses uniform CAD bodies. Overrides scale each body's inertia
about the geometric centroid. Assembly totals require every part. Rotor
inertia includes the impeller, shaft, spinner and screw about Z, excluding
unmodeled motor internals. Check the estimates against measured hardware.

## Propulsion stack and ducts

Add named motor, ESC and battery ratings in **Bench**. In **File → Propulsion
stack and ducts**, choose the three records, enter maximum pack voltage and
set box sizes and centers for the ESC and battery. The parametric motor stays
in place. Check its dimensions against the selected motor. Review compares
the voltage with the ESC limit and shows the lowest continuous current rating.
These are rating comparisons only. Replacing or removing equipment may
clear affected mass assignments. Confirm the listed changes before applying.

Enable any combination of intake, exhaust and thrust tube. Enter axial length,
free-end inner diameter and radial wall thickness for each straight or tapered
shell. Intake starts at the lip. Exhaust starts at the rear outlet and the
tube starts at the exhaust exit, or the outlet if exhaust is off. The shells
represent packaging surfaces. Attachment joints, wiring and cooling are
outside this model.

Apply checks the added bodies against the other solids, including each other.
Overlaps above 0.00001 mm³ block the change. Use Inspect, assembly or part STEP
and Materials and mass on the resulting bodies. Standalone JSON stores the
selected ratings and coordinates. Save the library separately to retain all
available choices. Use STEP for custom installation bodies.

## Hardware library

Open **Hardware** to load a commercial size study, keep an edited fan as a named
preset, or import a supplier STEP component. The default remains Powerfun.

| Template | Sourced geometry | Assumptions |
| --- | --- | --- |
| [WeMoTec Mini Fan evo](https://shop.wemotec.com/Mini-Fan-evo-9-blades) | 68 mm rotor, 9 blades, 69 mm class | 69 mm bore and 75 mm housing OD |
| [WeMoTec Midi Fan evo](https://shop.wemotec.com/Rotor-Midi-Fan-evo-11-blades) | Approximately 87.5 mm rotor, 11 blades, 89 mm class | 89 mm bore and 96 mm housing OD |

These editable starting points reuse the Powerfun motor, rail and remaining
geometry parameters. Verify against the actual parts before relying on fit.

Choose a part slot before importing a STEP. Select the component, enter the
XYZ rotations in degrees and XYZ translations in mm, and choose **Preview swap**.
WILLOW rotates about fixed X, Y and Z in that order through the supplier
origin, then translates in WILLOW coordinates. Use comma-separated values.
Export the substituted assembly from its preview. The
parametric workbench, HELIX installation and native feature export retain their
original editable parts.

In **Preview swap**, choose **Check interference**. WILLOW compares each
supplier solid with all retained parts including packages and ducts.
The report lists overlapping pairs first, with common volume in mm³.
Contact includes separations up to 0.000001 mm when there is no solid
intersection. A failed CAD operation stops the check and identifies the pair.
Review intended mounting contact before exporting. The check is optional
and does not block export after a warning. It excludes collisions within
the supplier file, rotation in service and the aircraft installation.

Select the supplier STEP and choose **Save study** to store the transform,
slot, supplier identity and exact EDF revision under a new name. Save the
SKYFALL project or standalone library to retain the study across sessions.
Select the study and choose **Preview swap** to reproduce the saved geometry.
If the active design has changed, the dialog flags the difference. Preview
uses the pinned revision and leaves the active design unchanged. To revise a
study, select its original STEP, edit the pose and save under a new name.
Remove dependent studies before removing a supplier STEP. A library with
studies uses version 2. Existing version 1 libraries remain readable.

SKYFALL includes the library and STEP bytes in the project. Use **Save library**
and **Import library** to share a standalone `.willowlib` file. A standalone
design JSON contains only the EDF parameters. Imported files are copied, so
moving the original STEP does not break the study. Duplicate names cannot
overwrite an existing entry.

## Compare measured propulsion runs

In **Bench**, add or select one motor, ESC and battery. Record the motor
speed constant in rpm/V and continuous current in A, the ESC continuous
current in A and voltage limit in V, and the battery series cell count,
capacity in mAh and continuous C rating. Select the EDF design that was
actually tested before importing the readings.

Choose **Import measured CSV**. Use a UTF-8 file up to 2 MiB with this header.

```csv
throttle_pct,voltage_v,current_a,thrust_n,rpm
```

For a moving test append `,airspeed_m_s` to the header and provide that
value on every row. Supply net thrust in newtons at a single airspeed per
file. Omitting airspeed means a static test. Use 2 to 10,000 distinct
throttle percentages from 0 through 100. WILLOW sorts the readings by throttle.
Give each run a unique name and record the source and test conditions.

Select up to six runs and choose a metric. The plot uses every sample.
The table shows up to 1,000 readings per run. Check conditions before
comparing curves, especially when the airspeeds differ.

| Quantity | Calculation |
| --- | --- |
| Input power in W | Measured voltage times current |
| Thrust per input in N/kW | 1,000 times thrust divided by input power |
| Overall propulsive efficiency in percent | 100 times net thrust times airspeed divided by input power |

Ratios are blank for zero input power. Efficiency is also blank for static
tests. The peak readings are checked against the entered motor and ESC
current ratings, ESC voltage limit and battery current rating in A
(capacity in Ah times continuous C rating). These flags compare the
entered ratings and measurements only.

Each run stores its samples, test conditions, original CSV SHA-256, EDF
revision and component ratings with the hardware library. Later edits leave
the recorded run intact. Save the SKYFALL project or use **Hardware** and
**Save library** in standalone mode. No performance curves ship with the
presets and no solver inputs are changed by the comparison.

### Analyze a measured duty cycle

In Bench select a reference run and optionally a separate repeat. Choose
**Analyze duty cycle**, then enter one throttle percentage and duration in
seconds per line, separated by a comma. The editable example uses the last
sample for 60 seconds and 80% usable charge. Replace these study assumptions
with your own. Calculations use the saved run and its recorded hardware.
**Verify source CSV** checks the file hash and reparses every reading.

Inside the sampled range the model interpolates voltage, current, thrust and
rpm at constant test airspeed. It calculates power from terminal readings,
integrates charge and energy over the holds, and repeats them to the charge
limit including a partial final hold. Negative margins identify exceedances.
Optional pack resistance estimates IR drop and I²R heat. Voltage is already
loaded, so drop is reported separately. Enter ambient temperature, thermal
capacitance, thermal resistance and temperature limit for a first-order
one-cycle pack estimate starting at ambient. The model omits changing
state of charge, cooling conditions, transients and voltage cutoffs.

A repeat reports RMSE only over overlapping throttle samples with the same
design, hardware and airspeed. Review ambient and test conditions separately.
Export a new JSON report to keep assumptions, hold results and source IDs.
These empirical estimates do not predict an untested geometry or qualify hardware.

## Edit the assembly

Choose **WILLOW** in the native SKYFALL host. Save includes the editable EDF
in the shared project. In HELIX, choose **Design State → Propulsion → Use project EDF**
to pin the current design. A separate JSON copy is optional under **File → Export JSON**.
The standalone editor is also available with the commands below. Select a component in the model tree or click
a part in the viewport. The inspector shows its design values beside the
Powerfun reference. Enter a number or finish typing to regenerate the affected
solids. Invalid combinations leave the last valid assembly on screen and
identify the fit relationship that needs attention.

| Component | Driving parameters and relationships |
| --- | --- |
| Housing & inlet | Housing OD, length, lip overhang and radial tip clearance. Bore diameter follows rotor diameter plus twice the clearance. The lip grows from the housing OD. |
| Impeller | Tip diameter, blade count, hub radial build, root-to-tip sweep and axial chord. Blade spacing follows count. The hub and spinner base follow the motor OD plus twice the hub build. Sweep controls the angle between the first and last blade loft sections. |
| Stator | Vane count and thickness. The stator follows the motor mounting face and spans the space between the motor sleeve and housing bore. |
| Motor & shaft | Case OD, shoulder-to-face length, face setback from the inlet, shaft extension, shaft OD and front bolt circle. The support plate shares the bolt pattern. |
| Spinner | Projection ahead of the inlet, with rigid overall length measured to the rearmost part. |
| Mounting rails | Center from the outlet, length, radial overhang, slot row offset, slot count per rail, pitch, width and length. Both flanges share the pattern. |

**Isolate** shows the selected component. The stator and rails share a solid
with the housing. Drag to orbit, middle-drag to pan and scroll to zoom. The
view cube snaps to its visible faces. The view selector also reaches opposite
faces and the isometric view.
**Wireframe** shows the display tessellation. **Fit** restores the isometric
view. Select **Assembly** to edit the project name or restore all reference
dimensions. **Restore section**, **Undo** (Ctrl+Z) and **Redo** (Ctrl+Y)
work on design edits. File save and export finish the current valid draft first.

### Detailed profiles

**Inspect** controls visibility, axial explosion spacing and an X, Y or Z
clipping plane in displayed millimeters. Flip reverses the retained side.
Close to orbit with the settings applied. Reset view clears the settings.
The cut is a visual clip with open faces. Measure reports original assembled
CAD dimensions, volume and minimum distance, independent of the display.
Zero distance alone cannot distinguish contact from a collision.

The inspector exposes 15 additional controls. Impeller twist rotates each
unwrapped section about mid-chord with a linear span law. Camber is a
parabolic axial offset. Chord ratio, rake and twist describe the outer
loft station before cylindrical trimming. Root fillets round the long blade
flanks. Reduce the radius if a blend cannot be built. Other sections control
vane stagger, sweep and clocking, relative barrel thickness, inlet radius,
motor vents, shaft relief, spinner profile and rail corners.

Changing a profile uses schema 5. Original values retain schema 4 and the
original revision. Use STEP for detailed profiles. Check for interference
after editing. These are reconstructed fit models.

## Run and verify

Use Python 3.12 and Tk from `propulsion/willow`.

```text
python -m pip install -r requirements-cad.txt
python -m willow_cad edit
python -m unittest discover -s tests -v
```

Select **WILLOW** on SKYFALL Home or the ribbon to open the editor inside
the workspace. Switching applications keeps the editor and its drafts open.
**Save** writes the shared `.skyfall` project. Use **File > Export JSON**
for a standalone copy.

If OpenGL fails during startup, set `WILLOW_RENDERER=software` before
launching SKYFALL. This optional display mode uses Numba in the WILLOW
runtime to draw the same triangles on the CPU with flat shading. Camera,
picking, isolation, sections and exploded views use the same part positions.
It does not change CAD or export geometry. Set `WILLOW_RENDERER=opengl`
to use the standard VTK display.

WILLOW uses CadQuery 2.8.0. The native SKYFALL host runs the same editor in
the suite's configured HELIX CAD runtime. A source checkout can also select
a WILLOW interpreter through `SKYFALL_WILLOW_PYTHON`. Standalone projects are
WILLOW JSON files and the editor exports a named STEP assembly in millimeters.

To check a variant, change **Impeller → Blade count** to 10, then change
**Housing & inlet → Housing length** to 83.125 mm. Save, reopen and export STEP.
Verify ten blade tips, the front of the inlet at Z = 83.125 mm and the housing
outlet at Z = 0. The Powerfun column continues to show 12 blades and 81.1 mm.

## Export a single STEP part

Choose **File → Export part STEP** and select a part. **Export STEP** on
the toolbar still exports the whole assembly. The part command applies
the current valid edit and retains the WILLOW coordinate system in mm.
The housing, stator and mounting rails share one solid. An export leaves
the project save state and the installed HELIX revision unchanged.

```text
python -m willow_cad export design.json impeller.step --part Impeller
```

The eight parametric IDs are `Shroud_and_stator`, `Inlet_ring`, `Motor_case`,
`Motor_end_bell`, `Motor_shaft`, `Impeller`, `Spinner` and `Spinner_screw`.
Legacy fixtures list their own parts in the menu. An unknown CLI part
returns the available IDs and produces no output file.

## Verification before STEP export

WILLOW writes to a temporary file, then reopens the STEP. This applies to
individual parts, complete assemblies, legacy fixtures and supplier studies.
It checks millimetre units, component names and solid counts. For each solid
it checks closed shells, positive volume, volume agreement within one part
per million and bounds and centroid within 0.001 mm of the original position.
An individual part must contain one solid. A supplier slot in an assembly
can contain several. WILLOW compares each body even if the reader reorders
them. Failure preserves the previous file. These checks cover the transfer.
Physical fit and supplier dimensions require separate verification.

## Send to SolidWorks

On Windows, open SolidWorks and complete sign-in. Choose local, empty default
part and assembly templates in **Tools → Options → Default Templates**. Run
WILLOW under the same Windows account and privilege level. The standalone
requirements include pywin32. STEP export remains available without SolidWorks.

1. Open a parametric design. For a saved schema 3 Powerfun drawing, select
   **Enable component parameters** first. The older three-part fixtures use STEP.
2. Select **Send to SolidWorks** on the toolbar or in **File**. Select a parent
   folder. Each run creates a separate subfolder and unique filenames so other
   open assemblies can keep their references.
3. Leave SolidWorks idle while WILLOW builds, checks and saves the eight parts.
   The finished assembly opens in SolidWorks. Keep its `.SLDASM` file and all
   eight `.SLDPRT` files together.

The exporter uses the SolidWorks API directly. Open an individual part from
the assembly to edit its sketches and features. The shroud includes a revolved
housing, a motor carrier, a stator loft and circular pattern, mounting rails
and cuts. The impeller includes a hub, a blade loft and circular pattern, and
a revolved tip cut. The remaining parts use revolved profiles and the appropriate
holes, vents or screw recess. Components are fixed at the shared origin.
The sketches are underdefined. WILLOW's 26 driving inputs stay in the project
and are not linked to SolidWorks equations. Changes in either application
do not update the other automatically.

The impeller's root and tip sections extend onto planes to cap the SolidWorks
loft. The root is buried in the hub and a final cut trims the outer diameter.
The two CAD kernels interpolate the curved surfaces slightly differently.
Use the STEP export when the exact WILLOW surface is required.

Each export saves the input snapshot in `design.json` and progress in
`export.log`. It checks rebuilds, feature errors, pattern counts, one healthy
solid per part, component paths, fixed positions and volume differences
(up to 1% for the impeller and 0.01% for other parts). A successful run
writes `verified.json` with the project revision, feature names and measured
volumes. A stopped run retains its partial folder for diagnosis. A new run
creates a separate folder.

To use an existing Windows desktop session from a terminal, supply an existing
parent folder and either the default sample or a saved design.

```text
python -m willow_cad solidworks path/to/parent --sample
python -m willow_cad solidworks path/to/parent --file path/to/design.json
```

## Saved projects and headless use

New projects use schema 4 for the original 26 controls and schema 5 for
41 controls when detailed profiles change. Both support optional equipment,
ducts and mass assignments. Upgrade SKYFALL before opening extended records
in HELIX. Each file pins the source reference and geometry revision.
Dimensions use integer micrometers,
angles use integer millidegrees and counts are integers. The geometry key
covers every driver. Changing the project name changes its document revision.

Schema 3 drawings keep their original geometry until **Enable component
parameters** is selected. Conversion preserves the location of the rails on
shortened housings and can be undone. Schema 2 projects retain their
three-part envelope. Schema 1 retains the original synthetic fixture,
available with `python -m willow_cad sample --synthetic`.

```text
python -m willow_cad sample
python -m willow_cad inspect path/to/design.json
python -m willow_cad export path/to/design.json path/to/assembly.step
```

`sample` and `inspect` run without CadQuery. Export stages the finished file
in the destination directory. CLI export requires a new destination. The
desktop supports confirmed replacement. Named variants use their design name in STEP,
and the eight base component names stay stable across edits. [WILLOW project brief](../../software/skyfall/docs/WILLOW_PROJECT_BRIEF.md)
