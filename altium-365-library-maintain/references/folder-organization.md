# Existing Workspace folder organization

Use for moving existing components or models into the project's chosen tree.
Read [Workspace automation](workspace-automation.md) for native ownership,
bounded retries, evidence levels and the resumable journal. This procedure does
not require rebuilding tooling before a small move when reliable supported
readback already exists.

## Keep the decisions separate

- Explorer folders, Component Types used by the Components panel, and template
  default destinations are separate settings. Verify each requested change.
- When consolidating import staging trees, classify by verified component
  function. Keep source history in migration records/Origin/source notes rather
  than relying on the lookup path to preserve provenance. Record exceptions and
  ambiguous classifications instead of silently applying a generic type.
- Move existing items by exact identity; do not create replacements to reorganize
  folders. Preserve legitimate symbol variants and alternative footprints.
- Folder cleanup does not merge duplicates or remove them from searches. Keep
  duplicate review, lifecycle changes and deletion separate. Inspect managed
  content, projects and other noncomponent areas before proposing changes there.
- Reconcile template destinations so new items follow the intended organization;
  use [templates](templates.md) for narrow changes and related-item updates.

## Qualify the inventory and readback first

Capture the selected Workspace, source and destination folder IDs/paths, query
filters, item kind, capture time, revision scope and pagination/completeness.
Distinguish direct folder contents from recursive descendants. A browser view
that stops at 100 rows is partial unless further paging or another complete
acquisition is demonstrated. An empty parent grid does not prove an empty tree.
Local cache counts and names are planning hints; missing cache entries are not
evidence of missing live items. Do not derive overall completion from a partial
census.

Use current ItemGUID/RevisionGUID pairs where available, together with readable
Item ID/revision, folder, name, lifecycle, Component Type and affected references.
Record fields that cannot be read. If relying on native IDs/revisions, qualify
their uniqueness within the selected Workspace and state that evidence level;
do not claim fresh GUID preservation from GUIDs captured only before the move.

Before a large batch, demonstrate complete destination acquisition at the scope
that verification will require. A one-item move pilot qualifies that item and
route, not a much larger grid export. Capture both the source cohort and the
existing destination baseline. Reduce or partition the batch if complete
readback cannot be obtained; do not enlarge an unresolved cohort.

## Accept exports by their contents

An export completion dialog does not establish a valid inventory. Before using
a file for reconciliation:

1. Parse its actual encoding and delimiter. Native exports can be UTF-16 with
   semicolon delimiters and repeated column names; preserve column positions or
   disambiguate headers explicitly rather than silently overwriting fields.
2. Require the identity and comparison columns for the claim. Count data rows
   and unique record keys at the declared item/revision granularity. Multiple
   revisions of one item are not automatically duplicate records.
3. Reject malformed or missing identities, unexpected duplicate record keys,
   missing required columns and incomplete/truncated scopes. A header-only file
   from an expected nonempty scope is invalid, even if the grid looked populated.
   A genuinely empty scope needs independent fresh evidence of emptiness.
4. Reconcile against an independent roster/count, source manifest or qualified
   complete paging. Expected arithmetic is a check, not an observed count.
5. Preserve invalid files as diagnostics with an explicit invalid status/name;
   do not overwrite accepted baselines or include invalid files in totals.

After repeated failure use the bounded retry policy in Workspace automation.
Do not keep exporting the same failing grid through slightly different menus.

### Observed Explorer and browser pitfalls

These behaviors were qualified on Designer 26.11.1 and the November 2026
Workspace browser; recheck them when the UI or export format changes.

- Some native model CSVs quote every field but leave interior inch marks
  unescaped. A standard CSV parser can silently remove quotes as well as create
  extra columns. Preserve raw records, qualify explicit field boundaries against
  the actual schema, and reject ambiguity; do not merely accept the row count.
- In the tested model grid, Ctrl+A and Ctrl+Shift+End did not select all rows.
  Selecting the first row and extending with Shift+End worked. Confirm the
  exact count in the context menu and Move Item dialog against the saved roster.
  A highlighted viewport does not establish the whole selection.
- Browser navigation that changes only the folder hash can retain the preceding
  folder's rows. Reload or open a fresh tab and cross-check identities; the URL
  alone is insufficient. Folder lists capped at 100 remain samples.
- Browser search required character key events (`pressSequentially` in the
  tested browser tool); filling the textbox and pressing Enter did not execute
  the query. Confirm changed results. Pagination can persist across queries,
  and broad-result pages were observed to repeat/skip rows. Use exact revision
  searches for gaps and complete native exports for full-roster reconciliation.
- A moved model's browser detail pane returned `[No Name]` even after reload;
  the requested item was outside the destination's first 100 rows. Native
  Generic Search found the exact revision and its expanded Where-used parents.
  Treat this as a failed browser detail read, not evidence of a missing item.
  Use the qualified native fallback and state which reference fields it exposes;
  do not infer post-move GUID preservation from the pre-move browser URL.
- Native Explorer search also ignored `type_text` in the observed session;
  individual key events entered text. Inspect the actual textbox and returned
  identities before relying on a query. Finding the requested row does not
  establish that unrelated rows were filtered out.
- The same session's Save As filename field ignored `type_text` and Ctrl+A.
  Shift+Home from the end selected its text, and an individual key replaced it.
  A short, verified-unused temporary filename allowed the export to complete;
  the resulting file was then archived under a descriptive run-specific name.
  Inspect the filename before Save and check the actual output path afterward.
  Never overwrite an existing default export just because text entry failed.
- A broad saved-search export remained at Preparing data for about five minutes
  and was cancelled without a file. The same session's folder exports completed
  successfully. Treat search export as a separate, unqualified acquisition
  route; do not infer support from an offline parser or keep retrying it when
  folder batches already provide complete readback.

## Execute and verify a bounded move

Prepare an immutable manifest with an operation ID, Workspace, exact item IDs,
available GUIDs, expected revisions/source folders, destination folder IDs and
paths, source provenance, allowed changes and evidence paths. Record effective
permission inheritance and resolve any expansion outside existing authorization.
Honor approval already given; do not ask again for the same permission choice.

Refresh the intended records immediately before submission. Hold concurrent
revision/source changes for reconciliation instead of applying a stale manifest.
For an unproven route, pilot a representative small cohort and compare its
result. Start subsequent batches small enough to read back promptly; roughly
25–50 items is a possible initial cohort, not an Altium limit or a fixed target.
Increase only from measured readback capacity, and verify each bounded group
before starting the next group. A group can contain several small folder moves
when the move route and combined verifier are already qualified. Define the
group's exact roster and item limit first, preserve each folder's fresh complete
baseline and immutable manifest, and record its observed move outcome before
continuing. Keep submitted items pending full verification until one complete
destination comparison accounts for every arrival and every pre-existing record.
Check representative Where-used references and previews per group, with extra
samples when different content or observed changes warrant them. Any ambiguous
response stops the group for immediate reconciliation; do not continue merely
because emptiness or success was expected.

Repeated full destination exports after every tiny source folder add cost without
improving every-item coverage when an exact combined comparison is available.
Qualify grouping against saved source exports and an independently captured
destination baseline. Include a deliberately missing or changed record when
testing the comparison. Time a completed group before estimating the remaining
duration, and qualify cross-folder selection separately.

After refresh/requery, reconcile every intended destination item/revision and
folder. Compare names, lifecycle, metadata, Origin/source notes and relevant
model links; confirm pre-existing destination records remain accounted for.
Allow only planned differences and explicitly identified server bookkeeping.
Investigate unexpected changes rather than silently excluding those columns.
When export schemas differ, compare shared fields and report unobserved fields;
a missing column does not establish a deleted parameter. Date serialization can
differ: retain raw values and justify any narrow tolerance from the actual
formats rather than granting a universal time allowance.

In the tested symbol moves, numeric Release Date values rounded to the nearest
second, and some displayed Update Date values advanced one second. All other
exported fields except Folder were unchanged. Record exact before/after values
and validate this pattern per item before treating it as serialization: observed
deltas were under 0.50001 seconds, with a 10-microsecond numeric representation
tolerance around the nearest integer second. This is a qualified observation,
not permission to ignore timestamps or a claim about the server's cause.
Validate the displayed Update Date delta independently: the tested fields could
round in opposite directions, and Update Date's hidden fractions were not exported.
Some exported source values were a few microseconds below an exact half-second
and rounded upward after a move. Require the destination to be within the stated
tolerance of an integer second and the source-to-destination delta to remain
within the half-second bound. Determine the target integer from the destination.
Include half-second boundary cases and rejected larger or noninteger changes
when validating a comparator.

For model moves, check affected Where-used references at the recorded level and
use a representative native preview where useful. Parent ID membership, reference
revision metadata, GUID preservation and rendered appearance are distinct claims.
See [model maintenance](model-maintenance.md) for shared-model constraints.

Source emptiness is supporting evidence only. If the move was submitted but
destination readback fails, mark it submitted/unknown with verification pending.
Keep the manifest and last evidence, stop dependent moves, and reconcile all
intended IDs at the destination before retrying any write. Do not repeat a move
because a dialog timed out or the destination export was empty.

## Tooling that supports this workflow

Prefer complete read-only inventory and an offline verifier before faster write
automation. Store helper code in the project's designated tooling repository,
outside hardware project folders, and private run data with the project. Probe
current supported API/connector capabilities; a native scripting or MCP surface
does not by itself provide Workspace folder CRUD.

When implementing a verifier/ledger, qualify it with a scope larger than one
page, a header-only “successful” export, duplicate record keys, the same name with
a wrong GUID, unexpected revision/model changes and an interrupted batch. Reports
must derive verified and pending counts from per-item state. A future guarded
move command should check expected source/revision, emit per-item receipts and
fresh postconditions, and reconcile an operation ID before resubmission. A native
controller lease should prevent simultaneous owners; instructions alone do not
implement that mechanism.
