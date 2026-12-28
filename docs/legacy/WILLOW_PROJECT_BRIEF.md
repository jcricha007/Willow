# WILLOW in the original SKYFALL suite

Historical installation guide. For new projects see the [standalone setup](../../README.md).

The Windows SKYFALL host keeps the WILLOW EDF editor and HELIX in the
same project. WILLOW owns the editable assembly, component identities,
mounting datum, hardware library and measured runs. HELIX owns the installed
revision, its placement and any cuts in the fuselage.

## From design to installation

1. Open **WILLOW** from Home. Start with the Powerfun fit model or choose
   a study in **Hardware**. Finish the design edits. **Save project** stores
   the editable design and hardware library inside the active `.skyfall`.
   JSON export remains available for standalone use.
2. In **HELIX**, open **Design State** and **Propulsion**. Choose **Use
   project EDF**. The detailed preview and assembly STEP use the eight base
   components plus any installed ESC, battery, intake, exhaust and thrust
   tube. The preview can display a temporary envelope
   during regeneration or when detailed CAD is unavailable.
3. Choose one or two engines and open **EDF installation**. Enter offsets
   from the HELIX engine centers in mm and roll, pitch and yaw in degrees.
   For a pair, edit both rows or mirror the first placement across the
   center plane. Both instances share the same EDF revision. Check the fixed
   single-engine fuselage lips before installing a pair or shifting a fan.
4. Choose **Preview fit and cuts** to review centers and clearance warnings.
   The pair check uses oriented boxes and fuselage checks use sampled geometry.
   Existing aircraft ducts and nacelles stay at their nominal stations.
   Choose **Check interference** for a separate static CAD report on the
   proposed pose and cuts. It checks every installed part against the other EDF
   and the installed airframe solids. Enable internal structure to check
   fitted skins, frames, ribs and webs. When the plan specifies physical
   cuts, the report checks the same machined members, adhesive clearances
   and root fittings as the structural STEP kit. If the proposed installation
   changes the design, rebuild and review the connection plan before checking
   the fabricated assembly. With internal structure off the check uses the
   filled CAD bodies with their modeled openings. Both modes include modeled
   spar stock. Review contact separately from positive overlap in mm³. A failed
   build leaves the report incomplete. Close the report before editing,
   then run it again after any change. It never applies the proposal.
5. Placement alone leaves the fuselage intact. Optionally select **Cut duct
   opening** with an axial length, **Cut mounting holes**, or both. Round
   holes follow the slot centers and slot width. Preview the local layout and
   CAD volume change, then choose **Apply**. A missed cut or split solid
   blocks the change. Clear either option, choose **Suppress both**, or
   choose **Undo cuts** to recall the previous settings. Review and apply
   the change to keep it.
6. After a WILLOW edit, **Review EDF update** in HELIX shows design changes
   and fit checks. Active cuts are checked again. Accepting the revision
   retains placement and cut settings. Canceling keeps the installed design.
   A project can store different editable and installed revisions.
7. Save, move and reopen the project. The installed EDF, transforms and
   library travel with it. No external JSON, STEP or measurement file is
   required to reopen the saved records.

## Package synchronization

Configure **File → Propulsion stack and ducts** and **File → Materials and
mass** in WILLOW before selecting or reviewing the design in HELIX. Each
fan receives the full package. A pair therefore includes two batteries
when a battery is installed. The conservative clearance cylinder stays
centered on the original EDF. Existing aircraft openings and nacelles are
independent of WILLOW duct bodies. Confirm clearance after each edit.

For a fully assigned package, adoption evaluates CAD mass and saves the
result with its revision. The aircraft engine component uses this estimate
unless its own explicit mass takes precedence. **Preview fit and cuts**
reports combined package mass, center of gravity and any free duct ends in
aircraft coordinates. Partial assignments leave mass unassigned. Adopting
a different revision recomputes the estimate. Saved projects reopen without
the catalog. No thrust curve or dry mass is inferred.

## Hardware and measured data

**Hardware** stores custom EDF presets and copies of supplier STEP parts.
A supplier part can replace a slot in a separate aligned preview and STEP
export. **Save study** retains the XYZ rotations and translation, embedded
supplier reference, slot and EDF revision. Reopen it through **Preview swap**.
HELIX continues to use the parametric assembly. Commercial studies
identify assumed dimensions. Verify those dimensions against the product.

**Bench** compares measured thrust, input power, thrust per kW, rpm and
efficiency with the selected motor, ESC and battery. Each run records its
own hardware and design. Static measurements omit propulsive efficiency.
Performance data stays in WILLOW. See the [workbench guide](../../propulsion/willow/README.md)
for the drawing assumptions, CSV columns, formulas and standalone commands.

## Regression checks

- Start with a generic solid for the four combinations of duct and mounting
  cuts. Check suppression, undo, missed cuts and split solids before testing
  an installed model. Read back the HELIX STEP to verify the actual openings.
- Change a dimension while a pair is installed. Check both decline and
  acceptance, then save and reopen a moved project with its original files
  unavailable. Verify the exact revision, offsets, angles and all selected parts.
- Use synthetic readings only in tests. Check metric units, missing ratios,
  rating flags, invalid inputs and recovery of the stored run after reopening.
