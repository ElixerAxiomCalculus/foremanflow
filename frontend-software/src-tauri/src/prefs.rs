use std::path::Path;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::State;

use crate::Shell;

/// What the shell itself remembers. Keys never belong here; they are in the key file of the backend.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Prefs {
    pub name: String,
    pub company: String,
    pub size: String,
    pub heavy_dir: Option<String>,
    pub setup_step: u8,
    pub setup_done: bool,
    pub notify: bool,
    /// For the SEC, until the service takes them into the key file.
    pub contact_name: String,
    pub contact_email: String,
    pub auto_download: bool,
    pub beta: bool,
    pub skip_version: String,
    /// The version whose news were shown.
    pub seen_version: String,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            name: String::new(),
            company: String::new(),
            size: "basic".into(),
            heavy_dir: None,
            setup_step: 1,
            setup_done: false,
            notify: false,
            contact_name: String::new(),
            contact_email: String::new(),
            auto_download: true,
            beta: false,
            skip_version: String::new(),
            seen_version: String::new(),
        }
    }
}

/// Written whole beside the old file and moved over it.
pub fn write_whole(path: &Path, text: &str) -> std::io::Result<()> {
    if let Some(folder) = path.parent() {
        std::fs::create_dir_all(folder)?;
    }
    let partial = path.with_extension("part");
    std::fs::write(&partial, text)?;
    std::fs::rename(&partial, path)
}

impl Prefs {
    pub fn read(user: &Path) -> Self {
        let text = std::fs::read_to_string(user.join("app.json")).unwrap_or_default();
        serde_json::from_str(&text).unwrap_or_default()
    }

    pub fn write(&self, user: &Path) -> Result<(), String> {
        let text = serde_json::to_string_pretty(self).map_err(|e| e.to_string())?;
        write_whole(&user.join("app.json"), &text).map_err(|e| format!("The settings could not be saved: {e}"))
    }
}

pub type Held = Mutex<Prefs>;

#[tauri::command]
pub fn prefs(shell: State<Shell>) -> Prefs {
    shell.prefs()
}

/// Changes only the named fields; unknown names are refused.
#[tauri::command]
pub fn prefs_save(shell: State<Shell>, changes: serde_json::Map<String, serde_json::Value>) -> Result<Prefs, String> {
    shell.change_prefs(|old| merged(old, changes))
}

fn merged(old: &Prefs, changes: serde_json::Map<String, serde_json::Value>) -> Result<Prefs, String> {
    let mut all = serde_json::to_value(old).map_err(|e| e.to_string())?;
    let fields = all.as_object_mut().ok_or("no settings")?;
    for (name, value) in changes {
        if !fields.contains_key(&name) {
            return Err(format!("There is no setting named {name}"));
        }
        fields.insert(name, value);
    }
    serde_json::from_value(all).map_err(|_| "A setting has a wrong value".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn change(value: serde_json::Value) -> Result<Prefs, String> {
        merged(&Prefs::default(), value.as_object().unwrap().clone())
    }

    #[test]
    fn only_known_fields_change() {
        assert_eq!(change(json!({"name": "A"})).unwrap().name, "A");
        assert!(change(json!({"token": "x"})).is_err());
        assert!(change(json!({"notify": "yes"})).is_err());
    }

    #[test]
    fn a_broken_file_gives_the_usual_settings() {
        let folder = std::env::temp_dir().join(format!("ff-prefs-{}", std::process::id()));
        assert_eq!(Prefs::read(&folder), Prefs::default());
        let kept = Prefs { name: "Łucja".into(), ..Default::default() };
        kept.write(&folder).unwrap();
        assert_eq!(Prefs::read(&folder), kept);
        std::fs::write(folder.join("app.json"), "{").unwrap();
        assert_eq!(Prefs::read(&folder), Prefs::default());
        std::fs::remove_dir_all(folder).unwrap();
    }
}
