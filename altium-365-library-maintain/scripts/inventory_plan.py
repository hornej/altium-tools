"""Create a folder plan from a frozen Altium Workspace cache for offline review."""
import argparse
import collections
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import UUID

KINDS = {
    "cb3c11c4-e317-11df-b822-12313f0024a2": "Component",
    "cb09a478-e317-11df-b822-12313f0024a2": "Footprint",
    "cb22da24-e317-11df-b822-12313f0024a2": "Symbol",
    "cb8a2ed6-e317-11df-b822-12313f0024a2": "Simulation",
    "d26647d6-2546-4945-852e-cde06b7e55ad": "Component template",
}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_csv(path, rows):
    if not rows:
        return
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build(db_path, output, workspace_id, *, diode_pilot_folder=None, template_root_prefixes=()):
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    before = digest(db_path)
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("pragma quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite quick_check failed for the cache")
        folders = {r["Guid"].lower(): dict(r) for r in db.execute("select * from Folders")}
        tags = {r["Guid"].lower(): json.loads(r["Content"]) for r in db.execute("select * from Tags")}
        scores = collections.defaultdict(set)
        for s in db.execute("select Guid,CategoryId from ScoredDocuments"):
            if s["Guid"].startswith("R_") and s["CategoryId"]:
                scores[s["Guid"][2:].lower()].add(s["CategoryId"].replace("\\", "/").strip("/"))
        records = [json.loads(r[0]) for r in db.execute("select Content from ItemRevisions")]

    def tree_path(guid, records, name_key, parent_key, trail=()):
        guid = (guid or "").lower()
        if not guid:
            return ""
        if guid in trail:
            raise ValueError("Cycle in folder/type tree")
        if guid not in records:
            return "[unresolved " + guid + "]"
        r = records[guid]
        return "/".join(filter(None, [tree_path(r.get(parent_key), records, name_key, parent_key,
                                               trail + (guid,)), r[name_key]]))

    paths = {g: tree_path(g, folders, "Hrid", "ParentFolderGuid") for g in folders}
    by_path = collections.defaultdict(list)
    for guid, path in paths.items():
        by_path[path].append(guid)
    type_paths = {g: tree_path(g, tags, "HRID", "ParentTagGUID") for g in tags}
    if len({r["GUID"].lower() for r in records}) != len(records):
        raise ValueError("Duplicate revision GUID in the cache")
    by_item = collections.defaultdict(list)
    for r in records:
        by_item[r["ItemGUID"].lower()].append(r)
    folder_counts = collections.Counter(r.get("FolderGUID", "").lower() for r in records)
    canonical = {p.rsplit("/", 1)[-1]: p for p in by_path
                 if p.startswith("Components/") and p.count("/") == 1 and p != "Components/Models"}
    aliases = {"Crystals & Oscillators": "Crystals&Oscillators", "Mechanicals": "Mechanical"}

    def category_destination(category):
        pieces = category.split("/")
        leaf = aliases.get(pieces[-1], pieces[-1])
        if leaf in ("NPN", "PNP", "NMOS", "PMOS"):
            leaf = "Transistors"
        if leaf == "Ferrite Beads":
            leaf = "Inductors"
        if leaf == "Wireless":
            return "", "Wireless taxonomy needs review; do not equate to Radio&RF automatically"
        return canonical.get(leaf, ""), ""

    plans = []
    for item_guid, revisions in sorted(by_item.items()):
        # Keep all observed revisions; this does not claim one is the current server revision.
        revisions.sort(key=lambda r: (r.get("CreatedAt", ""), r["HRID"]))
        r = revisions[-1]
        source_guids = sorted({x.get("FolderGUID", "").lower() for x in revisions})
        source_paths = sorted({paths.get(g, "[unresolved " + g + "]") for g in source_guids})
        kind = KINDS.get(r["ContentTypeGUID"].lower(), "Unknown")
        known_types = sorted({cat for x in revisions for cat in scores[x["GUID"].lower()]})
        source = source_paths[0] if len(source_paths) == 1 else ""
        destination = ""
        reason = ""
        basis = ""
        if len(source_guids) != 1:
            reason = "Cached revisions disagree on item folder; refresh live Item"
        elif kind == "Component":
            leaf = source.rsplit("/", 1)[-1]
            from_folder, _ = category_destination(leaf)
            from_type, type_problem = category_destination(known_types[0]) if len(known_types) == 1 else ("", "")
            if len(known_types) > 1:
                reason = "Conflicting historical cached Component Types; refresh exact current revision"
            elif from_folder and from_type and from_folder != from_type:
                reason = "Functional folder conflicts with cached Component Type"
            elif from_type:
                destination, basis = from_type, "Exact revision cached Component Type"
            elif from_folder and leaf != "Uncategorized":
                destination, basis = from_folder, "Existing functional folder; Component Type still needs readback"
            else:
                reason = type_problem or "No qualified function/category; inspect exact live component"
        elif kind in ("Footprint", "Symbol", "Simulation"):
            target = {"Footprint": "Footprints", "Symbol": "Symbols", "Simulation": "Simulations"}[kind]
            destination = source if source.startswith("Components/Models/" + target) else "Components/Models/" + target
            basis = "Native content type; preserve every distinct model Item and revision"
        elif kind == "Component template":
            destination = "Managed Content/Templates/Component Templates"
            basis = "Native template content type; preserve template Item and revision"
        else:
            reason = "Content kind is outside the qualified cache mapping"
        destination_guids = by_path.get(destination, [])
        if destination and len(destination_guids) != 1:
            reason = "Destination folder missing or ambiguous; qualify/create before moving"
        operation = "hold" if reason else ("retain" if destination == source else "proposed_move")
        plans.append({
            "vault_guid": workspace_id, "item_guid": item_guid, "item_id": r["ItemHRID"],
            "observed_revision_ids": ";".join(x["HRID"] for x in revisions),
            "observed_revision_guids": ";".join(x["GUID"] for x in revisions),
            "name": r.get("Comment", ""), "description": r.get("Description", ""), "content_kind": kind,
            "source_folder_guids": ";".join(source_guids), "source_paths": ";".join(source_paths),
            "cached_type_paths": ";".join(known_types), "destination_path": destination,
            "destination_folder_guid": destination_guids[0] if len(destination_guids) == 1 else "",
            "operation": operation, "basis": basis, "review_reason": reason,
            "execution_gate": "LIVE_REFRESH_REQUIRED; no writes authorized by this file alone",
            "source_guid_fields": ";".join(sorted({x.get("SourceGUID", "") for x in revisions} - {""})),
        })
    folder_rows = []
    for g, r in sorted(folders.items(), key=lambda x: paths[x[0]]):
        content = json.loads(r["Content"])
        params = {v["HRID"]: v.get("DefaultValue") for v in content.get("FolderParameters", {}).get("$values", [])}
        folder_rows.append({"folder_guid": g, "path": paths[g], "parent_guid": r["ParentFolderGuid"],
                            "folder_type_guid": r["FolderTypeGuid"], "cached_revision_count": folder_counts[g],
                            "template_item_guid": params.get("TemplateItemGUID", ""),
                            "template_revision_guid": params.get("TemplateRevisionGUID", ""),
                            "cache_updated_at": r["UpdatedAt"], "cache_expires_at": r["ExpireAt"]})
    summary = {"evidence_scope": "local_cache_snapshot_not_live_inventory", "vault_guid": workspace_id,
               "source_database": str(db_path), "sha256": before,
               "revision_count": len(records), "item_count": len(plans), "folder_count": len(folders),
               "type_count": len(tags), "operations": dict(collections.Counter(p["operation"] for p in plans)),
               "kinds": dict(collections.Counter(p["content_kind"] for p in plans)),
               "moves_by_kind": dict(collections.Counter(p["content_kind"] for p in plans if p["operation"] == "proposed_move")),
               "live_writes": 0, "live_completeness_verified": False,
               "model_binary_content_included": False, "current_part_choices_included": False,
               "source_history": "Original migration records retained; current folder and source GUID fields preserved here"}
    if len(plans) != len({p["item_guid"] for p in plans}):
        raise ValueError("Duplicate item GUID in the plan")
    if any(not p["destination_folder_guid"] for p in plans if p["operation"] != "hold"):
        raise ValueError("Missing destination folder GUID in the plan")
    if any(not p["execution_gate"].startswith("LIVE_REFRESH_REQUIRED") for p in plans):
        raise ValueError("Missing live refresh requirement in the plan")
    if digest(db_path) != before:
        raise ValueError("The cache changed during planning")
    summary["checks"] = ["SQLite quick_check", "Unique revision GUIDs", "One row per Item GUID",
                         "Unique existing destination for every proposed move", "Source hash unchanged"]
    template_prefixes = ("Components/", *template_root_prefixes)
    reports = {
        "item-destination-map.csv": plans,
        "review-holds.csv": [p for p in plans if p["operation"] == "hold"],
        "folder-inventory.csv": folder_rows,
        "folder-template-followups.csv": [
            r for r in folder_rows if r["template_item_guid"] and r["path"].startswith(template_prefixes)
        ],
        "component-types.csv": [
            {"type_guid": g, "path": path} for g, path in sorted(type_paths.items(), key=lambda x: x[1])
        ],
    }
    if diode_pilot_folder:
        reports["diode-pilot-candidates.csv"] = [p for p in plans if p["source_paths"] == diode_pilot_folder]

    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "plan"
        staged.mkdir()
        for filename, rows in reports.items():
            write_csv(staged / filename, rows)
        (staged / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        staged.rename(output)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Frozen SQLite cache from the selected Workspace")
    parser.add_argument("output", type=Path, help="New directory for the CSV reports and summary.json")
    parser.add_argument("--workspace-id", type=UUID, required=True,
                        help="Workspace GUID to record as vault_guid in the reports")
    parser.add_argument("--diode-pilot-folder", metavar="PATH",
                        help="Exact source folder for the optional diode-pilot-candidates.csv")
    parser.add_argument("--template-root-prefix", action="append", default=[], metavar="PREFIX",
                        help="Also include template follow-ups under this path prefix (repeatable)")
    args = parser.parse_args()
    build(args.database.resolve(strict=True), args.output.resolve(), str(args.workspace_id),
          diode_pilot_folder=args.diode_pilot_folder, template_root_prefixes=args.template_root_prefix)
