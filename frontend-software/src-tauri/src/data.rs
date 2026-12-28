use std::path::Path;
use std::process::{Command, Stdio};

use serde::Serialize;
use tauri::{AppHandle, State};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

use crate::folders::Folders;
use crate::job::Job;
use crate::prefs::Prefs;
use crate::service::{python, surroundings};
use crate::Shell;

#[derive(Serialize)]
pub struct DataInfo {
    folder: String,
    user_bytes: u64,
    heavy_folder: String,
    heavy_bytes: u64,
    last_backup: Option<String>,
}

/// Files with several names on the disk are counted once for each name, so this can be a little high.
fn bytes_in(folder: &Path) -> u64 {
    let Ok(entries) = std::fs::read_dir(folder) else { return 0 };
    entries
        .flatten()
        .map(|e| match e.metadata() {
            Ok(m) if m.is_dir() => bytes_in(&e.path()),
            Ok(m) => m.len(),
            Err(_) => 0,
        })
        .sum()
}

fn last_backup(folders: &Folders) -> Option<String> {
    let names = std::fs::read_dir(folders.user.join("backups")).ok()?.flatten();
    let days = names.filter_map(|e| Some(e.file_name().to_str()?.split_once('-')?.1.get(..8)?.to_string()));
    days.filter(|d| d.bytes().all(|b| b.is_ascii_digit())).max()
}

#[tauri::command(async)]
pub fn data_info(shell: State<Shell>) -> DataInfo {
    let prefs = shell.prefs();
    let heavy = shell.folders.heavy(&prefs);
    DataInfo {
        folder: shell.folders.user.display().to_string(),
        user_bytes: bytes_in(&shell.folders.user),
        heavy_bytes: bytes_in(&shell.folders.models(&prefs)) + bytes_in(&shell.folders.runtimes(&prefs)),
        heavy_folder: heavy.display().to_string(),
        last_backup: last_backup(&shell.folders),
    }
}

#[tauri::command(async)]
pub fn data_open(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    app.opener().open_path(shell.folders.user.to_string_lossy(), None::<&str>).map_err(|e| e.to_string())
}

/// Asks for a place and saves everything there in one ZIP file. Gives the path, or nothing when the user went back.
#[tauri::command(async)]
pub fn data_export(app: AppHandle, shell: State<Shell>) -> Result<Option<String>, String> {
    let chosen =
        app.dialog().file().set_file_name("ForemanFlow-data.zip").add_filter("ZIP", &["zip"]).blocking_save_file();
    let Some(target) = chosen.and_then(|c| c.into_path().ok()) else { return Ok(None) };
    let prefs = shell.prefs();
    let mut command = Command::new(python(&shell.folders.runtime(&prefs)?));
    surroundings(&mut command, &shell.folders, &prefs)
        .args(["-m", "app.data"])
        .arg(&target)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    let job = Job::new().map_err(|e| e.to_string())?;
    let done = job.spawn(&mut command).and_then(|mut c| c.wait()).map_err(|e| e.to_string())?;
    if done.success() {
        Ok(Some(target.display().to_string()))
    } else {
        Err("The file could not be written. Choose another place, or free some space.".into())
    }
}

const GONE: &str = "delete-all.txt";

/// The window's own files are in use, so the folder is deleted at the start that follows at once.
#[tauri::command(async)]
pub fn data_delete(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    std::fs::write(shell.folders.root.join(GONE), "asked by the user").map_err(|e| e.to_string())?;
    shell.keeper.stop();
    app.restart()
}

/// Runs before anything is opened. The large parts stay, because they hold nothing of the user.
pub fn finish_delete(folders: &Folders) {
    let marker = folders.root.join(GONE);
    if !marker.exists() {
        return;
    }
    for _ in 0..50 {
        if !folders.user.exists() || std::fs::remove_dir_all(&folders.user).is_ok() {
            let _ = std::fs::remove_file(&marker);
            return;
        }
        std::thread::sleep(std::time::Duration::from_millis(200));
    }
}

/// Another drive for the large parts, chosen by the user in the guide.
#[tauri::command(async)]
pub fn heavy_choose(app: AppHandle, shell: State<Shell>) -> Result<Prefs, String> {
    let Some(folder) = app.dialog().file().blocking_pick_folder().and_then(|c| c.into_path().ok()) else {
        return Ok(shell.prefs());
    };
    // A folder of its own, so the uninstaller never touches anything else.
    let own = folder.join("ForemanFlowParts");
    std::fs::create_dir_all(&own)
        .map_err(|_| "ForemanFlow may not write to this folder. Choose another one.".to_string())?;
    // The uninstaller reads this file, and it knows UTF-16 only.
    let text: Vec<u8> =
        std::iter::once(0xFEFF).chain(own.to_string_lossy().encode_utf16()).flat_map(u16::to_le_bytes).collect();
    std::fs::write(shell.folders.root.join("parts.txt"), text).map_err(|e| e.to_string())?;
    shell.change_prefs(|old| Ok(Prefs { heavy_dir: Some(own.display().to_string()), ..old.clone() }))
}

/// The usual place on the drive of Windows again.
#[tauri::command]
pub fn heavy_usual(shell: State<Shell>) -> Result<Prefs, String> {
    let _ = std::fs::remove_file(shell.folders.root.join("parts.txt"));
    shell.change_prefs(|old| Ok(Prefs { heavy_dir: None, ..old.clone() }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deleting_takes_the_user_folder_and_nothing_else() {
        let root = std::env::temp_dir().join(format!("ff-data-{}", std::process::id()));
        let folders = Folders { user: root.join("user"), program: root.join("program"), root: root.clone(), old: None };
        std::fs::create_dir_all(folders.user.join("raw")).unwrap();
        std::fs::create_dir_all(root.join("models")).unwrap();
        std::fs::write(folders.user.join("raw").join("a"), "12345").unwrap();
        assert_eq!(bytes_in(&root), 5);
        finish_delete(&folders);
        assert!(folders.user.exists());
        std::fs::write(root.join(GONE), "").unwrap();
        finish_delete(&folders);
        assert!(!folders.user.exists() && root.join("models").exists() && !root.join(GONE).exists());
        std::fs::remove_dir_all(root).unwrap();
    }
}
