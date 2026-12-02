# Backplane and Altium tooling

Run these PowerShell examples from the `altium-tools` checkout. Set `$project`
and `$pcb` to the saved child project's absolute paths. Set `$run` to an output
directory outside the hardware checkout. Each command that prepares inputs takes
a new output path.

```powershell
$py = '.\.venv\Scripts\python.exe'
$mcpPy = Join-Path $env:USERPROFILE '.codex\venvs\altium-mcp-7754716\Scripts\python.exe'
$review = '.\altium-design-review\scripts'
$ipc = '.\altium-365-library-maintain'
```

## Schematic-to-PCB comparison

For a saved-file comparison, use CPython 3.12 with Altium Monkey
`2026.11.26`, Node and the installed `hardware-design-review` connectivity
companion with Universal Netlist `1.16.1`. The companion accepts an explicit
path through `--connectivity-tool`. [Companion installation and coverage](../altium-design-review/references/connectivity-integration.md)

```powershell
& $py "$review\pre_eco.py" --project $project --pcb $pcb --variant '<Default>' --out "$run\saved.json"
& $py "$review\pre_eco.py" --project $project --pcb $pcb --variant '<Default>' --compile-in "$run\compile" --out "$run\compiled.json"
```

The second command copies the project, its declared documents, managed device
sheets and adjacent annotation into a fresh directory. The running Windows
Altium instance opens that copy, resolves the top sheet, forces a compile and
exports the flattened physical pin memberships. The tool compares every tuple
with the saved-source extraction and checks source hashes again before writing
the PCB report. The compile directory retains the native TSV, execution record
and normalized membership. The compile helper can retry once when the server
confirms the first request never started. It retains both attempt records.
A disagreement leaves the schematic comparison there
for diagnosis. For a nonstandard MCP installation, pass `--mcp-python` and
`--mcp-launcher`. A project with documents outside its directory needs a portable
copy for native compilation.

Use `--native-comparison <membership.json>` for independently captured evidence
or `--connectivity <report.json>` to reuse an existing companion report whose
recorded sources still match. A plain saved-file run leaves the native compile
to the caller. Automatic native capture covers the default variant. Named
assembly variants retain the limitations of the companion.

Read `differences`, `unassigned_single_pin_nets` and `unchecked` alongside
`counts`. The comparison checks presence, saved footprint names, physical pin
numbers and all PCB pads sharing each number. An unassigned pad on a named
single-pin net such as `PB6` is a difference. An unassigned pad with its
Altium-style generated name, such as `NetU1_23`, stays in the singleton review
list. The name alone cannot establish intentional disconnection. Pin swaps,
alternate pin-to-pad maps, routing and native ECO execution require their own
review. A successful command writes findings even when differences exist.

## Revision viewer

Use Windows x64, Git and Node 24. The installer verifies the SHA-256 of the
release archive and each of the protocol helpers before installing them under
`.cache/backplane` in the tooling checkout. Run `install` once per installation.
New review bundles use v0.16.5. Existing v0.16.4 bundles select their original runtime when it is installed. [Pinned Backplane release](https://github.com/BackplaneWorks/Backplane/releases/tag/v0.16.5)

```powershell
& $py "$review\backplane_review.py" install
& $py "$review\backplane_review.py" prepare --project $project --base HEAD~1 --head HEAD --out "$run\revision"
& $py "$review\backplane_review.py" view --bundle "$run\revision"
```

The viewer uses independent local Git checkouts with no configured remotes.
It registers both revisions in a temporary, loopback-only Backplane hub. The
desktop viewer stays open until you close it. Select the base or head project
to inspect its board, schematic and 3D views. To select a particular sheet
or board, supply project-relative `--sheet` or `--pcb` during `prepare`.
The hashes in `review.json` tie the selected inputs to the prepared bundle.

For a headless check or cross-probe, run the following on the prepared bundle.
Choose a designator present on the selected sheet.

```powershell
& $py "$review\backplane_review.py" view --bundle "$run\revision" --check --probe-ref R9
```

Open `board-diff.svg` and `schematic-diff.svg` for the removed and added
geometry. `viewer-verification.json` records geometry counts, cross-probe hits
and receipt of the 3D mesh from both revisions. These are drawing comparisons.
A net reassignment can leave all visible geometry identical.

Altium title blocks can include the render-time clock or full checkout path.
When Git shows that every changed path is a PcbDoc, the saved schematic inputs
are identical. The sheet overlay records that fact and `schematic-render-diff.svg`
retains the raw visual comparison. For commits that change other files, sheet
overlays show the actual rendered differences, including any dynamic title fields.

## IPC footprints

The JSON input names the package family and each footprint. Enter the
manufacturer's dimensions in millimetres, using the package's named columns.
The example uses the TI D SOIC-8 dimensions from Backplane's worked recipe.
Use a new output directory for each command. [SOIC-8 example](../altium-365-library-maintain/examples/ipc-soic8.json) · [Package column definitions](../altium-365-library-maintain/scripts/ipc_batch_columns.txt)

```powershell
& $py "$ipc\scripts\ipc_footprints.py" prepare --spec "$ipc\examples\ipc-soic8.json" --out "$run\ipc-input"
& $mcpPy "$ipc\scripts\ipc_footprints.py" generate --spec "$ipc\examples\ipc-soic8.json" --out "$run\ipc-generated"
```

`prepare` writes the validated CSV and input JSON. `generate` also drives
Altium's installed **IPC Compliant Footprint Wizard** extension, saves
`Generated.PcbLib`, then reopens it and reads its native primitives.
`readback.json` contains the library hash, pad numbers, local coordinates,
sizes, rotations, shapes, layers and track endpoints. The generator uses
one Windows Altium instance, English wizard controls and the patched Altium MCP
environment with pywin32. Set `--mcp-server` to the `server` directory of
another checkout of the patched pin. Native acceptance here covers SOIC-8.
Other package schemas come from the column table. Library release and
Workspace item assignment are separate operations.

## MCP script timeouts

The workstation's stdio launcher loads the patched `coffeenmusic/altium-mcp`
checkout. New server processes acquire one shared sandbox lock. Each generated
script must claim its own permit before its body can execute. If cancellation
wins before that claim, the result is `cancelled_before_start` with
`safe_to_retry: true`. If execution has started, a timeout returns
`started_outcome_unknown` with `safe_to_retry: false`. Check the affected
target before submitting another edit. A process interrupted during recovery
leaves the next caller able to detect an unresolved run.
An existing Altium dialog, or a confirmation that appears before the script
starts, returns `blocked_by_dialog` and leaves the prompt with its owner.

For a fresh MCP v0.8.0 checkout at **7754716f41c39f886200ee33fbbc57c5a3b02471**,
set `$backend` to its directory, apply the patch from this repository, then
reconnect the MCP client. An already
running server loads the new Python code on restart. [Backend revision](https://github.com/coffeenmusic/altium-mcp/tree/7754716f41c39f886200ee33fbbc57c5a3b02471) · [Patch](../altium-design-review/backends/altium-mcp-7754716-admission.patch) · [MIT license](../altium-design-review/backends/altium-mcp-LICENSE.txt)

```powershell
$patch = (Resolve-Path '.\altium-design-review\backends\altium-mcp-7754716-admission.patch').Path
git -C $backend apply --check $patch
git -C $backend apply $patch
```

The archived v0.5.1 patch reproduces the retry guard used by the November
installation. It applies to upstream commit `9ad05d3009912d54ed183221abd244bb86f18696`.
[Archived patch](../altium-design-review/backends/altium-mcp-9ad05d3-admission.patch) · [v0.5.1 source](https://github.com/coffeenmusic/altium-mcp/tree/9ad05d3009912d54ed183221abd244bb86f18696)

## Qualification

On December 2, 2026, Backplane 0.16.5 rendered the board, schematic and 3D
meshes of both Bluetooth Sentinel revisions. R9 cross-probed to 32 board and
10 schematic primitives on each. An existing 0.16.4 bundle passed with its
recorded runtime. With Universal Netlist 1.16.1 and Altium Monkey 2026.11.26,
the pre-ECO comparison reproduced the saved findings. A fresh project copy
included all 17 managed sheets and harness files and matched all 224 pin
memberships from the earlier Altium compile. The patched Altium MCP 0.8.0
server passed its 540 upstream and local tests. A fresh stdio connection
found the installed Altium executable and script project.

Verified locally on November 22, 2026 with Altium Designer 26.12.2, the
installed Bluetooth Sentinel example in disposable copies, and a fresh PcbLib.

| Workflow | Observed result |
| --- | --- |
| Pre-ECO | Native and saved schematic membership matched on 72 components and 224 pins. The baseline had 214 matching pins on multi-pin nets, two matching named singletons, eight unassigned generated singletons and one PCB-only logo. Changing only U4.33 from PB6 to PB7 added one pad-net difference. |
| MCP deadline | A deliberately delayed launch entered the Altium interpreter after its deadline and executed zero user edits. One subsequent request executed exactly once. |
| Native footprint | The reopened SOIC-8 had pads 1–8, a 1.27 mm pitch, 0.60 × 1.85 mm local pad size and a 7.40 × 5.50 mm mechanical-layer courtyard measured at the track centre lines. |
| Revision viewer | Moving U4.33 by 0.254 mm produced one removed and one added board primitive. Both revisions returned 3D meshes. R9 cross-probed to 32 board and 10 schematic drawing primitives on each revision. The desktop client also opened and exited successfully on an isolated Windows desktop. |

The layout comparison and timeout mechanism are local implementations. The
package column table is vendored from the pinned Backplane source. The viewer
uses the pinned release and its original wire codecs. [Backplane source revision](https://github.com/BackplaneWorks/Backplane/tree/712ce4e351d688437a418d0935aeb6c68e296f86) · [Upstream IPC recipe](https://github.com/BackplaneWorks/Backplane/blob/712ce4e351d688437a418d0935aeb6c68e296f86/deploy/skills/altium/recipes/pcblib_ipc_batch.pas) · [Backplane MIT license](../altium-365-library-maintain/scripts/backplane-LICENSE.txt)
