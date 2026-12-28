# WILLOW build plan and engineering audit

Reviewed 17 December 2026 against Project-Oxcart main `30c4dfee`. The
[original brief](https://github.com/Project-Oxcart/Project-Oxcart/blob/098f664785498a696b8a6bf2357b8c476f915033/software/skyfall/docs/WILLOW_PROJECT_BRIEF.md)
sets the acceptance criteria. The [installation guide](../../software/skyfall/docs/WILLOW_PROJECT_BRIEF.md)
describes the hosted workflow. The follow-up changes add verified STEP
transfers, saved supplier studies and static CAD interference reports for
supplier substitutions and HELIX installations.

## December 18 development sequence

The checklist tracks implementation in the review branches.

- [x] 1. Merge hosted discovery, saved studies, assembly readback and display themes.
- [x] 2. [#1203](https://github.com/Project-Oxcart/Project-Oxcart/pull/1203) adds 15 profile controls and verifies an edited model by STEP readback.
- [x] 3. [#1204](https://github.com/Project-Oxcart/Project-Oxcart/pull/1204) adds clipping, explosion, visibility and exact assembled measurements.
- [x] 4. [#1205](https://github.com/Project-Oxcart/Project-Oxcart/pull/1205) pins FOUNDRY densities and computes mass, CG and inertia with optional overrides.
- [x] 5–6. [#1207](https://github.com/Project-Oxcart/Project-Oxcart/pull/1207) installs Bench ratings, package envelopes and three optional duct bodies. The full fixture has 13 individually exportable bodies.
- [x] 7. HELIX reviews revisions, carries complete package mass into the aircraft and reports transformed CG and free duct ends. Tests cover partial assignments, explicit replacement, twins and offline reopen.
- [x] 8. [#1209](https://github.com/Project-Oxcart/Project-Oxcart/pull/1209) adds measured-curve estimates, repeat comparisons, source verification and duty-cycle reports. Synthetic tests exercise the calculation path.
- [x] 9. [#1211](https://github.com/Project-Oxcart/Project-Oxcart/pull/1211) verifies component import and scale in WHISPER, a tetrahedral mesh in ANVIL and bounded installed net thrust in REDPOINT.
- [x] 10. Add manufacturer records, traceable dimensional inspections and comparisons to published static points. Three Mini Fan evo configurations share one assumed fit geometry.

### Engineering follow-up

- [#1214](https://github.com/Project-Oxcart/Project-Oxcart/pull/1214) compares Bench predictions against independent interval measurements. Keep the original curve, logger file and test conditions together.
- [#1215](https://github.com/Project-Oxcart/Project-Oxcart/pull/1215) runs a three-level shaft displacement study in ANVIL. The illustrative end clamp and tip force require review for each installation.
- [#1216](https://github.com/Project-Oxcart/Project-Oxcart/pull/1216) adds a separate internal passage transfer. WHISPER meshes the annulus and solves steady potential flow at a supplied pressure rise and flow rate.
- [#1217](https://github.com/Project-Oxcart/Project-Oxcart/pull/1217) exercises both legacy free inlets and the current physical-lip baseline.

In HELIX open WILLOW installation, disable fixed fuselage lips and enable
**Align aircraft ducts and nacelles**. Preview the installation, inspect
the openings and attachments, then apply. This option is saved per project.
Unlinked designs retain their original stations. Linked ducts preserve the
entrance and end at the actual intake opening, including an optional WILLOW
inlet extension. The cowl follows the fan axis and the pylon root stays on
the aircraft. The links update reference lofts and external cowl geometry.
They do not cut a new internal passage, create a flow splitter or guarantee
clearance. Use the separate cut and interference tools to review the fit.

### Remaining acceptance work

- [ ] For 8 and 10, inspect a serialized unit, retain the completed sheet and original test files, compare repeat runs and check predicted duty-cycle consumption and temperature against independent measurements. Resolve unexplained deviations before relying on estimates.
- [ ] For 9, validate bearing reactions and stress convergence with measured loads, and compare installed flow against data. Blade-resolved rotation, viscous losses and wake interaction remain open.

WILLOW shells move with the assembly. Manufactured transitions, joints, electrical wiring
and adoption of supplier substitutions remain separate. CAD mass assumes
uniform material distribution. Use measured package masses when available.

## December 17 audit baseline

| Area | Evidence and limits | Status |
| --- | --- | --- |
| Edit and reopen | Schema 4 stores 26 drivers. Tests cover exact units, legacy files, undo, redo, failed regeneration and stale drafts. | Verified locally |
| CAD and STEP | The editor and exporter share eight solids. The original brief included individual STEP files. Main offered only whole assemblies. This change adds named single-solid export from File and the CLI. | Verified locally |
| Install in HELIX | One EDF revision can drive one or two placements. Tests exercise mirroring, independent offsets and angles, revision review, declined changes, failed preflight and moving the saved project. | Verified locally |
| Optional cuts | Tests cover all four combinations on a generic panel, failed cuts, suppression, undo and aircraft STEP readback with a through-spar channel. | Verified locally |
| Commercial studies | Powerfun is the drawing-based default. Both WeMoTec studies reuse assumed dimensions. Supplier studies preserve translation, rotation and source revision. | Fit studies only |
| Bench | Measured CSV runs retain test conditions, component ratings, source digest and design snapshot. Tests use synthetic data. HELIX receives geometry only. | Software verified, physical data unverified |
| SolidWorks | Feature replay, error handling and export bookkeeping have local tests. A live Windows export, independent reopen and rebuild remain deferred. | Native acceptance open |

## Findings in priority order

1. **Quick clearance remains approximate.** HELIX checks a pair using oriented
   boxes and samples the fuselage. A passing cut verifies the removed material.
   It cannot prove clearance to spars, ribs or the second fan. Moving a fan
   leaves existing ducts and nacelles at their nominal stations. Use the new
   on-demand CAD report to evaluate the modeled solids at the proposed pose.
2. **Supplier alignment was temporary.** Saved studies now pin the source
   design, STEP digest, slot and six pose values. A project relocation test
   deletes the original file and verifies the recovered position and rotation.
3. **Assembly verification now covers each export.** A staged readback checks
   units, names, solid inventory, shell closure, volumes, centroids and bounds.
   Supplier slots support multiple solids. A failed check preserves the old file.
4. **Discovery text was stale.** [PR #1159](https://github.com/Project-Oxcart/Project-Oxcart/pull/1159)
   corrected the hosted editor description.

## Work sequence

- [x] **Individual STEP export.** Use stable IDs, honor pending edits and retain
  the outlet datum. Reopen the staged file and reject a wrong name, open shell,
  extra component, nonpositive or changed volume, or shifted bounds. Failures
  must leave any prior file intact.
- [x] **Check interference on demand.** Start with a WILLOW supplier swap.
  Compare the replacement to the seven retained parts. Report the two part
  names and intersection volume in mm³. Distinguish face contact, penetration,
  separation and a failed CAD operation. Test clear, touching, overlapping and
  multiple-body fixtures. Keep the expensive operations out of live editing.
- [x] **Check installed geometry in HELIX.** Reuse the installed transforms
  and applied cuts. Check fan-to-fan and selected structural parts. Separate
  intentional mounting contact from interference. Include mirrored, rolled
  and independently offset pairs, then invalidate results on revision,
  pose, cut or structure changes.
- [x] **Save supplier studies.** Pin the EDF revision, supplier digest, slot
  and rigid transform. Reopen a moved project without the supplier file,
  reproduce the alignment and flag stale studies after a design change.
  Keep adoption in HELIX explicit.
- [x] **Verify whole assembly transfers.** Compare names and per-slot body
  counts, bounds and volumes before publication. Test extra and missing
  bodies, wrong units, supplier compounds and failed replacements.
- [ ] **Complete native acceptance when scheduled.** Export the default and
  an edited design to SolidWorks. Reopen both assemblies with the source
  project closed. Check all eight references, feature rebuilds, pattern
  counts and measured volumes against the saved reports.

## Verification record

The audit matched 41 WILLOW-related source, test and documentation files to
GitHub by blob ID. The integration test workspace also used the updated HELIX,
SKYFALL and COREWEAVE Python modules from main. Local checks used Windows,
Python 3.12 and CadQuery 2.8.0. No live SolidWorks or powered bench runs were
performed.

- The unmodified WILLOW suite passed 51 tests and 125 subtests. The HELIX
  and SKYFALL WILLOW selections passed 33 tests.
- After the STEP changes, 88 combined tests passed. After adding supplier
  checks, the WILLOW and SKYFALL rerun passed 63 tests and 139 subtests.
  Together with the 26 HELIX tests from the combined run, this covers
  89 distinct tests. The supplier changes do not modify HELIX.
- Each of the three built-in presets produced eight solids. Across 28 part
  pairs per preset, no common volume exceeded 0.00001 mm³. This checks the
  three modeled assemblies at rest. It gives no running-clearance guarantee.
- A synthetic 4 × 8 × 6 mm insert in the motor case slot at (0, 0, 10) mm
  exported with a 132.476 mm³ shaft overlap. The new preview report identified
  that pair and classified the other six as separated. Additional tests cover
  a two-body replacement, face contact and a failed CAD operation.
- A separate Gmsh 4.15.2 process imported each of the eight edited STEP files
  as one named volume. It found ten cylindrical blade tips and an inlet vertex
  at Z = 83.125 mm. Relative volume differences from the CAD source stayed
  below 0.000001. Gmsh and CadQuery both use Open CASCADE.
- The fitted airframe case checked 216 pairs across eight EDF parts and 27
  aircraft parts. Separate tests cover rotated twins, an independent pose
  change and a through-spar with both cut options active.
- Gmsh also read three legacy solids, eight standard solids and nine solids
  in a study with two bodies in the motor case slot. Another saved study
  retained its 192 mm³ insert at Z = 10 mm even after changing the active EDF.

Run the following in a configured SKYFALL source environment with the WILLOW,
HELIX and SKYFALL Python roots available. Use a desktop session for the Tk tests.

```powershell
$integration = (Get-ChildItem software/prism/tests/test_willow*.py, software/skyfall/tests/test_willow*.py).FullName
python -m pytest propulsion/willow/tests @integration -o addopts= -q -rs
```
