use std::path::{Path, PathBuf};

use sha2::{Digest, Sha256};
use tauri::{AppHandle, Manager};

use crate::prefs::Prefs;

/// Where everything lives. The program folder is only read.
#[derive(Clone, Debug)]
pub struct Folders {
    pub root: PathBuf,
    pub user: PathBuf,
    pub program: PathBuf,
    /// The version of the kept program, when the new one did not start.
    pub old: Option<String>,
}

/// Python and Node do not accept the long form of a Windows path everywhere.
pub fn plain(path: PathBuf) -> PathBuf {
    match path.to_str().and_then(|p| p.strip_prefix(r"\\?\")) {
        Some(short) if !short.starts_with("UNC") => PathBuf::from(short),
        _ => path,
    }
}

impl Folders {
    pub fn find(app: &AppHandle) -> Result<Self, String> {
        let root = match std::env::var_os("FOREMANFLOW_DATA_DIR").filter(|v| !v.is_empty()) {
            Some(given) => PathBuf::from(given),
            None => app.path().local_data_dir().map_err(|e| e.to_string())?.join("ForemanFlowData"),
        };
        let program = if cfg!(dev) {
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../backend")
        } else {
            app.path().resource_dir().map_err(|e| e.to_string())?.join("backend")
        };
        let program = plain(program.canonicalize().unwrap_or(program));
        let version = app.package_info().version.to_string();
        let (program, old) = match crate::back::chosen(&root, &version) {
            Some((kept, version)) => (kept, Some(version)),
            None => (program, None),
        };
        Ok(Self { user: root.join("user"), root, program, old })
    }

    /// The user can keep the large parts on another drive.
    pub fn heavy(&self, prefs: &Prefs) -> PathBuf {
        prefs.heavy_dir.as_ref().map(PathBuf::from).unwrap_or_else(|| self.root.clone())
    }

    pub fn models(&self, prefs: &Prefs) -> PathBuf {
        self.heavy(prefs).join("models")
    }

    pub fn runtimes(&self, prefs: &Prefs) -> PathBuf {
        self.heavy(prefs).join("runtime")
    }

    /// Named after the lock file, so another set of packages gets another folder. Short, because Windows limits paths.
    pub fn runtime(&self, prefs: &Prefs) -> Result<PathBuf, String> {
        let lock = std::fs::read(self.program.join("uv.lock")).map_err(|e| format!("uv.lock: {e}"))?;
        let hash = Sha256::digest(&lock);
        let name: String = hash.iter().take(6).map(|b| format!("{b:02x}")).collect();
        Ok(self.runtimes(prefs).join(name))
    }

    pub fn logs(&self) -> PathBuf {
        self.user.join("logs")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn long_form_is_removed() {
        assert_eq!(plain(PathBuf::from(r"\\?\C:\a b")), PathBuf::from(r"C:\a b"));
        assert_eq!(plain(PathBuf::from(r"\\?\UNC\server\x")), PathBuf::from(r"\\?\UNC\server\x"));
        assert_eq!(plain(PathBuf::from(r"C:\a")), PathBuf::from(r"C:\a"));
    }
}
