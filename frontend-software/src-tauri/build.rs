// The page may call these commands and nothing else.
const COMMANDS: &[&str] = &[
    "service",
    "service_restart",
    "service_restore",
    "prefs",
    "prefs_save",
    "leave",
    "notify",
    "open_link",
    "computer",
    "setup_state",
    "setup_start",
    "setup_pause",
    "ollama_state",
    "ollama_open",
    "ollama_install",
    "data_info",
    "data_open",
    "data_export",
    "data_delete",
    "heavy_choose",
    "heavy_usual",
    "report_text",
    "report_save",
    "about",
    "back_use",
    "back_leave",
    "update_state",
    "update_check",
    "update_download",
    "update_install",
    "update_at_close",
    "update_skip",
];

fn main() {
    let manifest = tauri_build::AppManifest::new().commands(COMMANDS);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest)).expect("the Tauri build failed");
}
