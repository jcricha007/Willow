# WILLOW migration audit

Reviewed December 28, 2026. The standalone import is [f7b1780](https://github.com/jcricha007/Willow/commit/f7b1780e54c17f4d6fcef61b6b362dfd447408a0).
The [operator guide](../README.md) covers new files. See the [VALINOR handoff](../integration/valinor/README.md)
for the proposed package identity, working directory, save protocol and outstanding host changes.

## Provenance

The source snapshot was Oxcart main at `24c815a61f5376d144384d239f793e48ee4ef5b1`.
Every tracked file under `propulsion/willow` was checked against its original Git blob.
The imported subtree on GitHub has the same tree ID, `2260b98c9283de3341dc2d1748ea7ec7d447847c`.
The 55 files total 679,824 bytes. They include the 31 Python application modules,
18 test and consumer scripts, requirements, two guides, two workbench screenshots
and the tree mark. The suite tile used the same logo bytes. The existing rights
notice remains in [LICENSE](../LICENSE). The import contains no suite history,
host source, private project data, test run artifacts or application binaries.

The [original suite brief](legacy/WILLOW_PROJECT_BRIEF.md) explains the previous
installation behavior. The old [build plan](../propulsion/willow/BUILD_PLAN.md)
records historical engineering work. Its upstream review links may require access.

## Findings and changes

| Area | Finding | Action and evidence |
| --- | --- | --- |
| Launch | The source tree relied on running from the package directory. | A root launcher, package metadata and wheel include the logo. Headless project commands work without CadQuery. |
| Project completeness | EDF JSON omits the independent supplier library and bench records. | The new workspace bundles the two validated streams. Tests include ducts, assigned mass, a generated supplier STEP, a saved study and synthetic measurements. |
| Existing projects | Older suite files nest the native EDF and hardware records inside an application packet. | A read-only importer checks outer and inner manifests and payloads, never follows stored paths, and writes a fresh workspace. A synthetic project produced by the original suite writer round-tripped. |
| Rendering and tests | Windows reported an invalid handle during repeated Tk window creation under file descriptor capture. This occurred with both renderers. | Keep VTK for standalone CAD. Use CPU rendering by default for the staged workbench. Drain pending Tk idle events in tests and use Python-level capture. Check clipping through rendered output in both paths. |
| Native startup | The first software render could block while the control thread waited on stdin and the numerical library loaded. | Initialize the renderer before starting the reader. Two staged editor sessions passed with independent working files. |
| Save ownership | A host save must keep the exact version it acknowledged even if a new edit arrives. | The worker writes an exclusive snapshot and retains its revision and library until the matching digest arrives. Invalid drafts, stale acknowledgements, busy dialogs and broken connections have separate checks. |
| Materials | The optional catalog uses FOUNDRY's historical Python namespace. | A local catalog test exercised a real density pin and offline reopen. Missing catalog modules leave the saved assignments and manual mass entry available. The isolated stage ships no catalog. |
| HELIX | The aircraft owns its installed revision, engine count, offsets and cuts. | Native schema 4/5 JSON remains the transfer. The independent HELIX reader accepted eight synthetic 10 g assignments. Both the original aircraft bytes and the previous WILLOW revision survived an edit to a shared project. |
| Engineering consumers | Other tools own their geometry, solver and simulation workflows. | Keep the existing STEP, passage, ANVIL recipe and operating-map outputs. Solver acceptance and direct in-host actions require separate verification. |

## Verification boundary

Windows x64 testing used Python 3.12.5, CadQuery 2.8.0, VTK 9.6.2, Numba 0.68.1
and .NET SDK 10.0.405. The regression suite contains 96 tests plus 165 subtests.
The optional catalog test used a separate local FOUNDRY module tree. The package
was also staged independently with isolated Python and no suite imports.

The development bridge used VALINOR project and launcher sources at
`5c63858427fe54ba2a820537379821d0f1e4c856`. The workbench client from that
revision ran in a local harness with test doubles for registration, installation
and session management. The client, interpreter binding, native editor and
portable storage paths were real. The review script was checked with a DOM
test using the emitted summary. Signed installation and live WebView2
rendering remain host acceptance items.

The previous suite's automatic HELIX notification is outside this standalone
change. The receiving package needs its WILLOW reader and a host action for
reviewing a replacement design. Keep the installed aircraft revision until
the user accepts it. Native SolidWorks rebuilds, physical EDF validation,
supplier qualification and new CFD or structural solves were not performed.
