use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, State};

use crate::folders::Folders;
use crate::prefs::write_whole;
use crate::Shell;

/// What the service needs of the program folder. Nothing else is ever copied.
const PARTS: [&str; 5] = ["app", "config", "prompts", "pyproject.toml", "uv.lock"];

/// The version that answered last.
#[derive(Default, Serialize, Deserialize)]
struct Good {
    version: String,
}

#[derive(Serialize)]
pub struct About {
    version: String,
    /// The older version whose service runs, when the new one did not start.
    old: Option<String>,
    /// The version before this one can be used.
    can_go_back: Option<String>,
}

fn place(root: &Path) -> PathBuf {
    root.join("previous")
}

fn read(path: &Path) -> String {
    std::fs::read_to_string(path).unwrap_or_default().trim().to_string()
}

fn good_file(root: &Path) -> PathBuf {
    root.join("good.json")
}

fn good(root: &Path) -> String {
    serde_json::from_str::<Good>(&read(&good_file(root))).unwrap_or_default().version
}

/// The program of the version before, when this version was found not to start.
pub fn chosen(root: &Path, version: &str) -> Option<(PathBuf, String)> {
    let previous = place(root);
    let program = previous.join("backend");
    (read(&previous.join("use.txt")) == version && program.exists())
        .then(|| (program, read(&previous.join("version.txt"))))
}

fn copy(from: &Path, to: &Path) -> std::io::Result<()> {
    if from.is_file() {
        return std::fs::copy(from, to).map(|_| ());
    }
    std::fs::create_dir_all(to)?;
    for entry in std::fs::read_dir(from)?.flatten() {
        if entry.file_name() != "__pycache__" {
            copy(&entry.path(), &to.join(entry.file_name()))?;
        }
    }
    Ok(())
}

/// Keeps the program that works now, before an installer replaces it.
pub fn keep(folders: &Folders, version: &str) -> std::io::Result<()> {
    if folders.old.is_some() {
        return Ok(());
    }
    let (previous, partial) = (place(&folders.root), folders.root.join("previous.part"));
    let _ = std::fs::remove_dir_all(&partial);
    for part in PARTS {
        std::fs::create_dir_all(partial.join("backend"))?;
        copy(&folders.program.join(part), &partial.join("backend").join(part))?;
    }
    std::fs::write(partial.join("version.txt"), version)?;
    if previous.exists() {
        std::fs::remove_dir_all(&previous)?;
    }
    std::fs::rename(partial, previous)
}

fn version(app: &AppHandle) -> String {
    app.package_info().version.to_string()
}

fn possible(folders: &Folders, prefs: &crate::prefs::Prefs) -> Option<String> {
    let program = place(&folders.root).join("backend");
    if folders.old.is_some() || !program.exists() {
        return None;
    }
    let before = Folders { program, ..folders.clone() };
    let runtime = before.runtime(prefs).ok()?;
    crate::setup::marker(&runtime).exists().then(|| read(&place(&folders.root).join("version.txt")))
}

/// The service answered: this version works, and what no version needs any more can go.
pub fn ready(app: &AppHandle) {
    let shell = app.state::<Shell>();
    let (folders, prefs) = (&shell.folders, shell.prefs());
    if folders.old.is_some() || good(&folders.root) == version(app) {
        return;
    }
    let text = serde_json::to_string(&Good { version: version(app) }).unwrap_or_default();
    let _ = write_whole(&good_file(&folders.root), &text);
    let _ = std::fs::remove_dir_all(folders.root.join("cache").join("update"));
    let before = Folders { program: place(&folders.root).join("backend"), ..folders.clone() };
    let keep: Vec<PathBuf> = [folders.runtime(&prefs), before.runtime(&prefs)].into_iter().flatten().collect();
    for entry in std::fs::read_dir(folders.runtimes(&prefs)).into_iter().flatten().flatten() {
        let ours =
            entry.file_name().to_str().is_some_and(|n| n.len() == 12 && n.bytes().all(|b| b.is_ascii_hexdigit()));
        if ours && !keep.contains(&entry.path()) {
            let _ = std::fs::remove_dir_all(entry.path());
        }
    }
}

/// A new version that never answered gives way to the one before. True when the app starts again.
pub fn after_failure(app: &AppHandle, reason: &str) -> bool {
    let shell = app.state::<Shell>();
    let first = good(&shell.folders.root) != version(app);
    if !first || !["start", "slow", "ended", "migration"].contains(&reason) {
        return false;
    }
    go(app).is_ok()
}

fn go(app: &AppHandle) -> Result<(), String> {
    let shell = app.state::<Shell>();
    let prefs = shell.prefs();
    possible(&shell.folders, &prefs).ok_or("There is no earlier version to go back to")?;
    shell.setup.pause(app);
    shell.keeper.stop();
    // The database goes back to the state from before the update, if the update changed it.
    let _ = crate::service::recover(&shell.folders, &prefs, &["update"]);
    write_whole(&place(&shell.folders.root).join("use.txt"), &version(app)).map_err(|e| e.to_string())?;
    app.request_restart();
    Ok(())
}

#[tauri::command(async)]
pub fn about(app: AppHandle, shell: State<Shell>) -> About {
    About {
        version: version(&app),
        old: shell.folders.old.clone(),
        can_go_back: possible(&shell.folders, &shell.prefs()),
    }
}

#[tauri::command(async)]
pub fn back_use(app: AppHandle) -> Result<(), String> {
    go(&app)
}

/// Tries the new version once more.
#[tauri::command(async)]
pub fn back_leave(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    std::fs::remove_file(place(&shell.folders.root).join("use.txt")).map_err(|e| e.to_string())?;
    shell.keeper.stop();
    app.request_restart();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_working_program_is_kept_without_private_files() {
        let root = std::env::temp_dir().join(format!("ff-back-{}", std::process::id()));
        let program = root.join("program");
        for part in ["app/__pycache__", "config", "prompts", "data"] {
            std::fs::create_dir_all(program.join(part)).unwrap();
        }
        for file in ["app/main.py", "app/__pycache__/x.pyc", "pyproject.toml", "uv.lock", ".env", "data/a.db"] {
            std::fs::write(program.join(file), file).unwrap();
        }
        let folders = Folders { user: root.join("user"), program, root: root.clone(), old: None };
        keep(&folders, "1.0.0").unwrap();
        keep(&folders, "1.0.1").unwrap();
        let kept = root.join("previous").join("backend");
        assert!(kept.join("app/main.py").exists() && kept.join("uv.lock").exists());
        assert!(!kept.join(".env").exists() && !kept.join("data").exists() && !kept.join("app/__pycache__").exists());
        assert!(chosen(&root, "1.0.2").is_none());
        std::fs::write(root.join("previous/use.txt"), "1.0.2").unwrap();
        assert_eq!(chosen(&root, "1.0.2").unwrap().1, "1.0.1");
        // The next version is tried again.
        assert!(chosen(&root, "1.0.3").is_none());
        std::fs::remove_dir_all(root).unwrap();
    }
}
