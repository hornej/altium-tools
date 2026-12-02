---
name: altium-design-review
description: Review Altium BOMs, replacements, schematics, variants, PCB rules and xSignals, release readiness and manufacturing outputs. Use for design reviews, rule updates, PCB release checklists, OutputJob preparation, and saved-design or export rechecks. Compare compiled pins to PCB pads before an ECO and inspect board, sheet and 3D views across Git revisions.
---

# Altium design review

Turn the current design evidence into specific, traceable actions: affected
designators, present and proposed MFR/MPN, the reason, and what is still unverified.
Default to review. Apply edits when requested; preserve unrelated changes and
verify saved sources and regenerated outputs before saying a change is complete.

Keep this skill generic and reusable. Store board names, pin maps, component
choices, project-specific numerical limits and review findings with the project,
not in the skill. Supplier references are dated guidance, conditional on the
project's selected service. Derive design requirements from each target design;
use clearly illustrative examples without turning one project's implementation
into a default for others.

## Establish the review scope

- Resolve the exact `.PrjPCB`, board revision, assembly variant, BOM, and applicable
  PCB/PnP/OutJob. Follow project membership and reachable sheets rather than a
  recursive scan of every SchDoc or the newest CSV anywhere in a directory.
- For "check again", reread and hash the current exports. Record full input paths,
  export variant, modification time and SHA-256. Timestamps suggest freshness;
  they do not establish which saved design produced an export. Flag absent,
  ambiguous or stale inputs and unsaved Altium changes when observable.
- Read local design requirements and preserve the user's chosen standards,
  supplier constraints, build quantity, and fabrication status. A preference from
  one design is not a global preferred MPN or manufacturer.
- Review the requested scope. A focused resistor question does not require a full
  board audit; "all parts available" requires every in-scope orderable MPN.

## Schematic-to-layout and revision comparisons

For schematic-to-layout checks, run `scripts/pre_eco.py --project <PrjPcb> --pcb
<PcbDoc> --variant <variant> --out <new.json>` with Altium Monkey and the installed
`hardware-design-review` connectivity companion. Add `--compile-in <new scratch
directory>` for an independent Altium compile of the saved default-variant
sources. Read the pad differences, singleton list and unchecked footprints.

For a visual revision review, use `scripts/backplane_review.py prepare --project
<PrjPcb> --base <commit> --head <commit> --out <new directory>`, followed by
`view --bundle <directory>`. The `install` subcommand sets up the pinned viewer.
Use `--sheet` or `--pcb` on prepare to select one drawing, and `--probe-ref` on
view to record hits. Use the [command and qualification guide](../docs/backplane.md).

## Supplier constraints during design and review

When the board specification selects CircuitHub, use the
[CircuitHub service and fabrication checks](references/circuithub-design-requirements.md)
before component/package selection, stackup/rule setup and layout review, and
again at release. Record the fabrication profile and order service separately:
Value Proto adds build restrictions to ProtoBoard fabrication limits; general
CircuitHub capabilities do not establish eligibility for either service.
If only the supplier or an ambiguous label such as "proto spec" is recorded,
flag the missing selection and continue independent checks. Keep service-dependent
eligibility Open until resolved. Do not choose CircuitHub for other boards,
relax electrical requirements, or change fitting/service to obtain eligibility
without an explicit project decision. Keep that decision in the board's spec.

## BOM and procurement

Use [the export workflow](references/export-audit.md) for the bundled read-only
`scripts/audit_exports.py`. It detects metadata gaps/conflicts, duplicate identity
rows, nominal-value candidates, variant DNP leaks, BOM/PnP differences and changes
since a previous report. It does not qualify replacements or check live stock.

- Count BOM rows, unique MFR+MPN identities, physical references, quantity sum,
  explicit not-fitted rows and unresolved rows separately. Do not discard rows
  without an MPN. Reconcile quantity with expanded designators before totals.
- Interpret MFR/Manufacturer/MFG, MPN/Manufacturer Part Number, Supplier and
  SPN/Supplier Part Number as aliases for analysis. Preserve raw fields and flag
  contradictory aliases. Keep manufacturer choices and each Supplier/SPN pair
  coherent; numbered choices are alternatives, not a comma-separated order code.
- Treat IPN as the user's internal/PLM item number, distinct from MPN, SPN and
  Altium Item/revision IDs. Confirm the project's mapping and preserve its exact
  text when reconciling the BOM to PLM. Multiple Altium representations or
  manufacturer identities can legitimately share one IPN. Record sourcing
  approval and build use separately; an IPN alone establishes neither.
- Detect embedded `[NoParam]`, unresolved `=Parameter` expressions, incomplete
  module suffixes, and incorrect supplier SKUs. Manufacturer MPN and distributor
  SKU are distinct identities. Preserve meaningful punctuation, package suffixes,
  tolerance/temperature grades and packaging codes unless equivalence is sourced.
- Group candidates beyond identical footprint strings: verified library aliases
  and equivalent value notation can reveal missed splits. Same value/package,
  similar part names, or a distributor cross-reference are only candidate evidence.
- Classify each finding as metadata-only, qualified consolidation, conditional
  substitution, intentional split, or unresolved. Keep the reason for intentional
  differences. A unique MPN per row does not mean consolidation is finished.
- Before recommending a substitute, use [the component review criteria](references/component-review.md)
  and trace the actual circuit role. Choose a specific part only when the evidence
  supports it, and distinguish PCB compatibility from electrical qualification.
- Check exact MPN and supplier packaging against current distributor pages and
  lifecycle against manufacturer evidence. Record checked date, URL, stock,
  minimum/order multiple and lead time when material. Compare stock with required
  quantity plus the user's assembly allowance. A search snippet is provisional;
  inaccessible evidence means unverified, not available. Without build quantity,
  report stock counts rather than asserting sufficiency. Do not reuse historical
  stock or price as current. Provide checked/total coverage for a full availability audit.

## Schematic and assembly variants

Read [the schematic/variant workflow](references/schematic-variants.md) for a
variant audit or when a proposed part depends on circuit topology. The optional
`scripts/native_inventory.py` exposes saved SchDoc/PCB evidence through an existing
Altium Monkey installation without saving any design file.

For actual saved pin/net membership, use the optional
[connectivity integration](references/connectivity-integration.md), backed by
Universal Netlist in the installed `hardware-design-review` skill. Select the
project and assembly variant explicitly; retain parser and native evidence separately.

- Follow physical reference, source document and complete unique-ID/channel path.
  Multi-part symbols and repeated sheets are not duplicate physical components.
  An ambiguous mapping remains unresolved; never join repeated channels solely
  by the final UID segment or a logical designator.
- Treat schematic DNP text, saved variant fitting state, variant alternate parts
  and parameter overrides, BOM contents, and PnP contents as distinct evidence.
  A nearby label or net name does not prove ownership, connectivity or fit state.
- Resolve expected BOM/PnP exclusions from assembly policy (for example hand-fitted
  through-hole parts or fiducials). Compare reference sets, not just equal counts.
- Review how each relevant variant changes pull-ups, defaults, power paths,
  termination, boot straps and interfaces. An unpopulated resistor can change the
  behavior even when its own part number is valid. Trace pins/nets and consult
  exact device datasheets; render ambiguous regions when useful.
- Report native compile/ERC/DRC results only when actually run or current exports
  were inspected. Parsing files or passing export checks is not full design signoff.

## Grounding and attached-board interfaces

For ground/reference-plane review or compatibility with a mating board, read
[grounding and interface checks](references/pcb-grounding-interfaces.md). Inspect
actual copper and connected pins on both boards; distinguish cable mapping,
electrical I/O compatibility and configured functions where applicable.

## PCB rules and xSignals

Read [the PCB-rule and xSignal workflow](references/pcb-rules-xsignals.md) when
reviewing routing constraints or preparing an authorized rule update. Keep a
review read-only; an import package is not evidence that the PCB was updated.

For an authorized direct edit of a saved PCB, use
[programmatic rule updates](references/programmatic-pcb-rules.md). Check the
available engine's write support, protect the current editor state, and verify
that only the intended rule data changed. File readback and native DRC are
separate results.

- Use the target board's saved rules, classes, endpoints and stackup. Carry over
  design intent between boards only after resolving their different connectivity,
  assembly choices and impedance geometry.
- Distinguish a complete rule replacement from a small overlay, and verify the
  actual import behavior for the installed Altium version. A `.RUL` file does
  not create the xSignals, object classes or impedance profiles its queries need.
- Verify complete xSignal paths and class membership before enabling dependent
  rules. Report targeted DRC results and overall board DRC separately, including
  which checks were run against which saved revision.

## PCB release and manufacturing outputs

For a release review, use the [PCB release checklist](references/pcb-release-checklist.md).
Record Done, N/A or Open against the actual project and intended assembly variants,
with evidence for completion and a reason for exclusions. Keep the reusable master
blank; save the completed record with the project. Resolve applicable items without
turning optional features into requirements or claiming unavailable native checks.

For OutputJob setup or supplier packages, use
[OutputJobs and manufacturing files](references/outputjobs-manufacturing-files.md).
Recheck current supplier requirements, selected data sources, variant settings and
all output containers. Separate archived design evidence from the files the supplier
needs. Supplier import success and a zero-count DRC do not by themselves establish
release readiness.

After generating the selected outputs, use the optional
[CAM inspection handoff](references/connectivity-integration.md#manufacturing-output-handoff)
to inspect the actual Gerber/drill files with Gerbonara, including expected layer
roles and source hashes.

For ambiguous straight draws after a region in an absolute 2:5 imperial
top-copper Gerber, run `python scripts/check_antenna_gerber.py <top.GTL> <top_layer/features>`
from this skill directory. Supply the matching ODB++ features from the same
OutputJob run. The default check leaves the Gerber intact and returns 1 if a
verified draw needs explicit linear mode. Use `--apply` to write those G01
corrections in place.

## Recheck and handoff

For a design follow-up after managed-library metadata synchronization, compare
each placed component's saved Item/revision ID with the verified library target.
Report the designator, sheet, old/new revision and intended IPN. A library update
does not propagate into an already placed schematic or an old BOM by itself.
Review the native update differences, including intervening model/parameter
changes and variant overrides, before an authorized project update. Do not write
raw managed revision IDs into a SchDoc as a substitute for a coherent component
update. Verify the saved design and regenerated BOM IPN column afterward. Library
IPN matching/execution belongs to the companion maintenance skill's
[Arena workflow](../altium-365-library-maintain/references/arena-ipn.md).

Lead with remaining actionable items. Give exact designators and MPN changes,
metadata fields to correct, sourcing evidence and unresolved engineering checks.
For a new export, distinguish fixed, still open and newly introduced items.
Include compact scope/coverage so partial evidence cannot read as a complete audit.

After an authorized correction, check the source/library or variant used by the
design, then regenerated BOM/PnP where applicable. State what changed and verify
expected quantities, reference membership and remaining groups. Purchasing
consolidation need not change a routed PCB footprint; identical nominal package
names also do not establish pad compatibility. Do not force BOM row merging by
erasing useful footprint or assembly distinctions.

This skill is portable across Altium projects. Library migration and Altium 365
metadata publication remain separate workflows; if those skills are installed,
use them only when that additional operation is requested. A design-review request
does not authorize workspace import/release or a repository push.
