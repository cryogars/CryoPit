#!/usr/bin/env bash
# One entry point for the whole suite, so CI and a laptop run the same thing.
# Any failing suite fails the run; every suite runs regardless, so one bad
# commit shows all its damage in a single pass rather than one layer at a time.
set -uo pipefail
cd "$(dirname "$0")/.."

# Everything the suites create goes into one folder, removed at the end. Its name
# is short because Chrome keeps a socket in there, and macOS allows a socket's
# path 103 characters.
TMPDIR="${TMPDIR:-/tmp}"
TMPDIR="$(mktemp -d "${TMPDIR%/}/cp.XXXXXX")" || exit 1
export TMPDIR
trap 'rm -rf "$TMPDIR"' EXIT

# Each suite sets its own scratch data folder. This catch-all means one that
# forgets still gets a scratch folder and never reaches real field data in
# ~/CryoPit-data (CryoPit's default).
export CRYOPIT_DATA_DIR="$TMPDIR/data"
mkdir "$CRYOPIT_DATA_DIR"

fail=0
PYTHON_BIN="${PYTHON:-python3}"
NODE_BIN="${NODE:-node}"
run() {
  echo ""
  echo "──────── $1 ────────"
  shift
  "$@" || fail=1
}

run "density rules"        "$PYTHON_BIN" tests/test_density.py
run "CSV export"           "$PYTHON_BIN" tests/test_csv_export.py
run "sqlite guard"         "$PYTHON_BIN" tests/test_sqlite_guard.py
run "starting and stopping" "$PYTHON_BIN" tests/test_start_and_stop.py
run "density rail parity"  node tests/test_density_rail_parity.mjs
run "density exact parity" node tests/test_density_exact_parity.mjs
run "instrument states"     "$PYTHON_BIN" tests/test_instrument_state.py
run "archive integration"  "$PYTHON_BIN" tests/test_archive_integration.py
run "photo manifest" "$PYTHON_BIN" tests/test_photo_manifest.py
run "attachment consistency" "$PYTHON_BIN" tests/test_attachment_consistency.py
run "pit search" "$PYTHON_BIN" tests/test_pit_search.py
run "workspace" "$PYTHON_BIN" tests/test_workspace.py
run "security core" "$PYTHON_BIN" tests/test_security_core.py
run "backup / restore" "$PYTHON_BIN" tests/test_backup_restore.py
run "storage lifecycle" "$PYTHON_BIN" tests/test_storage_lifecycle.py
run "interface contract" "$PYTHON_BIN" tests/test_interface_contract.py
run "field transfer" "$PYTHON_BIN" tests/test_field_transfer.py
run "resource downloads" "$PYTHON_BIN" tests/test_resource_downloads.py
run "resource uploads" "$PYTHON_BIN" tests/test_resource_uploads.py
run "resource HEIC" "$PYTHON_BIN" tests/test_resource_heic.py
run "resource profiles" "$PYTHON_BIN" tests/test_resource_profiles.py
run "resource threads" "$PYTHON_BIN" tests/test_resource_threads.py
run "resource resilience" "$PYTHON_BIN" tests/test_resource_resilience.py
run "resource live server" "$PYTHON_BIN" tests/test_resource_live_server.py
run "resource sizing" "$PYTHON_BIN" tests/test_resource_sizing.py
run "weather multi-select" "$PYTHON_BIN" tests/test_weather_multiselect.py
run "ground-condition multi-select" "$PYTHON_BIN" tests/test_ground_multiselect.py
run "interface behaviour" "$NODE_BIN" tests/test_interface_ui.mjs
run "profile-table Enter navigation" "$NODE_BIN" tests/test_table_enter_navigation.mjs
run "pills" "$NODE_BIN" tests/test_pills.mjs
run "top bar" "$NODE_BIN" tests/test_topbar_home.mjs
run "one-click installers" "$PYTHON_BIN" tests/test_installers.py
run "settings"             "$PYTHON_BIN" tests/test_settings.py
run "weather multi-select UI" "$NODE_BIN" tests/test_weather_multiselect.mjs
run "ground-condition multi-select UI" "$NODE_BIN" tests/test_ground_multiselect.mjs
run "CSRF UI" "$NODE_BIN" tests/test_csrf_ui.mjs
run "instrument UI"         "$NODE_BIN"    tests/test_instrument_ui.mjs
run "LWC instrument"        "$NODE_BIN"    tests/test_lwc_instrument_ui.mjs
run "LWC live"              "$NODE_BIN"    tests/test_lwc_live.mjs
run "record workflow UI"    "$NODE_BIN"    tests/test_record_workflow_ui.mjs
run "draft restore UI"     "$NODE_BIN"    tests/test_draft_restore_ui.mjs
run "site limits UI"       "$NODE_BIN"    tests/test_site_limits_ui.mjs
run "validation audit"     "$NODE_BIN"    tests/test_validation_audit.mjs
run "CSRF token renewal"   "$NODE_BIN"    tests/test_csrf_refresh.mjs
run "campaign UI"          "$NODE_BIN"    tests/test_campaign_ui.mjs
run "attachment outbox"    "$NODE_BIN"    tests/test_attachment_outbox.mjs
run "attachment uploads"   "$NODE_BIN"    tests/test_attachment_flush.mjs
run "attachment manifest UI" "$NODE_BIN"   tests/test_attachment_manifest_ui.mjs
run "pit list UI" "$NODE_BIN"   tests/test_pit_list_ui.mjs
run "workspace UI" "$NODE_BIN"   tests/test_workspace_ui.mjs
run "printing"             "$NODE_BIN"    tests/test_print_ui.mjs
run "profile empty-state API" "$PYTHON_BIN" tests/test_profile_empty_state.py
run "profile empty states" "$NODE_BIN" tests/test_profile_empty_state_ui.mjs
run "profile figure"       "$PYTHON_BIN" tests/test_plot.py
run "grain shapes"         "$PYTHON_BIN" tests/test_grains.py
run "grain picker"         "$NODE_BIN"    tests/test_grain_picker.mjs
run "end-to-end smoke"     "$PYTHON_BIN" tests/test_smoke.py
run "Flask security" "$PYTHON_BIN" tests/test_flask_security.py
run "server logging" "$PYTHON_BIN" tests/test_server_logging.py
run "startup address" "$PYTHON_BIN" tests/test_startup_address.py
run "update notice" "$PYTHON_BIN" tests/test_update_notice.py
run "server validation" "$PYTHON_BIN" tests/test_server_validation.py
run "Recently Deleted"     "$PYTHON_BIN" tests/test_trash.py
run "backup folder"        "$PYTHON_BIN" tests/test_backup_folder.py
run "send and receive"     "$PYTHON_BIN" tests/test_send_receive.py
run "pits by email" "$PYTHON_BIN" tests/test_mail_api.py
run "pits by email UI" "$NODE_BIN" tests/test_mail_ui.mjs
run "layer photos" "$PYTHON_BIN" tests/test_layer_photos.py
run "layer photos UI" "$NODE_BIN" tests/test_layer_photos_ui.mjs
run "backup places"        "$PYTHON_BIN" tests/test_backup_places.py
run "backup API"           "$PYTHON_BIN" tests/test_backup_api.py
run "backup UI"            "$NODE_BIN"   tests/test_backup_ui.mjs
run "campaign" "$PYTHON_BIN" tests/test_campaign.py
run "coordinate transform" "$NODE_BIN"    tests/test_coords.mjs
run "place readout"        "$NODE_BIN"    tests/test_place.mjs
run "DOM behaviour"        "$NODE_BIN"    tests/test_dom.mjs

echo ""
if [ "$fail" -ne 0 ]; then
  echo "SUITE FAILED"
  exit 1
fi
echo "all suites passed"
