"""Selected unchanged domain checks, in a manager-created disposable Dev copy.

These are source-owned policy regressions, not a second implementation. They
exercise only synthetic fixtures. No astrid-dev CLI or live provider is run.
"""
import argparse
import json
from pathlib import Path
import sys
import unittest


SELECTORS = (
    "test_release_status.ReleaseStatusTests.test_progress_uses_otto_rows_with_legacy_final_cell_counts",
    "test_release_status.ReleaseStatusTests.test_read_only_refresh_check_and_drift",
    "test_release_status.ReleaseStatusTests.test_final_never_reads_current_plan_or_refreshes",
    "test_release_status.ReleaseStatusTests.test_pr_gate_checks_changed_snapshot_and_final_transition",
    "test_project_delivery.DeliveryCompositionTests.test_wrong_gap_filename_with_right_id_is_rejected",
    "test_project_delivery.DeliveryCompositionTests.test_arbitrary_vision_role_cannot_claim_foundational_enabler",
    "test_otto_delivery_pipelines.DelegatedDeliveryTests.test_frozen_open_done_and_draft_ledgers_stay_distinct",
    "test_otto_delivery_pipelines.DelegatedDeliveryTests.test_graph_refuses_bad_role_href_and_duplicate_frozen_row",
    "test_views.PlanCatalogViewTests.test_catalog_region_preserves_prose_and_generates_only_marker_and_table",
    "test_records.ProjectRecordTests.test_projects_partition_open_and_terminal_then_use_priority_and_folder_order",
    "test_release_carry.RepoTest.test_generates_both_tables",
    "test_release_carry.RepoTest.test_regeneration_is_idempotent",
    "test_release_carry.RepoTest.test_published_page_is_untouched_and_not_checked",
    "test_release_carry.RepoTest.test_fresh_renders_as_fresh_start_and_missing_stays_dash",
    "test_release_carry.RepoTest.test_rows_line_may_sit_in_next_release_while_source_is_open",
    "test_release_carry.RepoTest.test_stale_section_is_a_view_error",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    marker = json.loads((root / "DS1-DISPOSABLE.json").read_text(encoding="utf-8"))
    if marker["consumer"] != "astrid":
        raise ValueError("use the prepared disposable astrid-dev copy")
    sys.path.insert(0, str(root / "scripts"))
    suite = unittest.defaultTestLoader.loadTestsFromNames(SELECTORS)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({"selectors": SELECTORS, "tests": result.testsRun,
                      "failures": len(result.failures), "errors": len(result.errors),
                      "skipped": len(result.skipped)}))
    return 0 if result.wasSuccessful() and not result.skipped and result.testsRun == len(SELECTORS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
