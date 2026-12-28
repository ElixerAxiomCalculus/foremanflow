use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_updater::{Update, UpdaterExt};
use url::Url;

use crate::prefs::Prefs;
use crate::{back, Shell};

const DAY: u64 = 24 * 60 * 60;
const BETA: &str = "https://github.com/ElixerAxiomCalculus/foremanflow/releases/download/beta/latest.json";

#[derive(Clone, Debug, Default, Serialize)]
pub struct News {
    /// `none`, `checking`, `available`, `loading` or `ready`.
    state: String,
    version: String,
    size: u64,
    done: u64,
    /// The entries of the changelog that came with it.
    releases: serde_json::Value,
    at_close: bool,
    checked: u64,
    note: String,
}

#[derive(Default)]
struct Inner {
    news: News,
    update: Option<Update>,
    bytes: Option<Vec<u8>>,
}

#[derive(Clone, Default)]
pub struct Updates(Arc<Mutex<Inner>>);

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}

impl Updates {
    fn news(&self) -> News {
        self.0.lock().unwrap().news.clone()
    }

    fn change(&self, app: &AppHandle, change: impl FnOnce(&mut Inner)) {
        change(&mut self.0.lock().unwrap());
        let _ = app.emit("update", ());
    }

    /// At the start and once a day, also when the computer slept meanwhile.
    pub fn watch(&self, app: &AppHandle) {
        let (updates, app) = (self.clone(), app.clone());
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_secs(5));
            loop {
                if now().saturating_sub(updates.news().checked) >= DAY {
                    let _ = updates.check(&app, false);
                }
                std::thread::sleep(Duration::from_secs(600));
            }
        });
    }

    fn check(&self, app: &AppHandle, asked: bool) -> Result<(), String> {
        let prefs = app.state::<Shell>().prefs();
        if ["checking", "loading"].contains(&self.news().state.as_str()) {
            return Ok(());
        }
        let before = self.news().state;
        self.change(app, |i| (i.news.state, i.news.note) = ("checking".into(), String::new()));
        let found = wait(look(app, &prefs));
        let mut load = false;
        self.change(app, |i| {
            i.news.checked = now();
            match found {
                Ok(Some(update)) if asked || update.version != prefs.skip_version => {
                    if i.bytes.is_some() && i.news.version == update.version {
                        i.news.state = "ready".into();
                        return;
                    }
                    load = prefs.auto_download;
                    i.bytes = None;
                    i.news.state = "available".into();
                    i.news.version.clone_from(&update.version);
                    i.news.size = update.raw_json["size"].as_u64().unwrap_or(0);
                    i.news.releases = update.raw_json["releases"].clone();
                    i.news.at_close = false;
                    i.update = Some(update);
                }
                Ok(_) => i.news.state = "none".into(),
                Err(note) => {
                    i.news.state = if before == "checking" { "none".into() } else { before };
                    // Without the internet the daily check stays silent.
                    if asked {
                        i.news.note = note;
                    }
                }
            }
        });
        if load {
            self.download(app);
        }
        Ok(())
    }

    fn download(&self, app: &AppHandle) {
        let Some(mut update) = self.0.lock().unwrap().update.clone() else { return };
        // The time limit is for the check; a slow line may need long.
        update.timeout = None;
        self.change(app, |i| {
            i.news.state = "loading".into();
            i.news.done = 0;
            i.news.note.clear();
        });
        let (mut done, mut told) = (0u64, 0u64);
        let loaded = wait(update.download(
            |chunk, total| {
                done += chunk as u64;
                if done - told > 500_000 {
                    told = done;
                    self.change(app, |i| (i.news.done, i.news.size) = (done, total.unwrap_or(i.news.size)));
                }
            },
            || {},
        ));
        self.change(app, |i| match loaded {
            Ok(bytes) => {
                i.news.size = bytes.len() as u64;
                i.news.done = i.news.size;
                i.news.state = "ready".into();
                i.bytes = Some(bytes);
            }
            Err(error) => {
                log(app, &format!("the update could not be fetched: {error}"));
                i.news.state = "available".into();
                i.news.note = "The update could not be fetched, or its signature did not fit. Nothing was changed. Try again later.".into();
            }
        });
    }

    /// Hands over to the installer and ends the app. It comes back only when something went wrong.
    fn install(&self, app: &AppHandle, restart: bool) -> Result<(), String> {
        let shell = app.state::<Shell>();
        if shell.keeper.busy() {
            return Err("A run is still moving. The update waits for its end.".into());
        }
        let (update, bytes) = {
            let inner = self.0.lock().unwrap();
            (inner.update.clone(), inner.bytes.clone())
        };
        let (Some(update), Some(bytes)) = (update, bytes) else { return Err("The update is not here yet".into()) };
        let version = app.package_info().version.to_string();
        back::keep(&shell.folders, &version)
            .map_err(|e| format!("This version could not be kept for the way back: {e}"))?;
        shell.setup.pause(app);
        shell.keeper.stop();
        let done = update.restart_after_install(restart).install(bytes);
        shell.keeper.start(app);
        done.map_err(|e| {
            log(app, &format!("the update could not be installed: {e}"));
            "The installer did not start. A virus scanner may have stopped it. Nothing was changed.".into()
        })
    }

    /// Chosen for the evening: installs while the app closes.
    pub fn closing(&self, app: &AppHandle) {
        let news = self.news();
        if news.at_close && news.state == "ready" {
            let _ = self.install(app, false);
        }
    }
}

/// Commands already run inside the async runtime, where waiting is only allowed on a thread of its own.
fn wait<T: Send>(task: impl std::future::Future<Output = T> + Send) -> T {
    std::thread::scope(|s| s.spawn(|| tauri::async_runtime::block_on(task)).join())
        .unwrap_or_else(|panic| std::panic::resume_unwind(panic))
}

fn log(app: &AppHandle, line: &str) {
    use std::io::Write;
    if let Ok(mut file) = crate::service::log_file(&app.state::<Shell>().folders.logs(), "setup") {
        let _ = writeln!(file, "{line}");
    }
}

async fn look(app: &AppHandle, prefs: &Prefs) -> Result<Option<Update>, String> {
    let words = |_| "GitHub could not be asked. Check the internet connection and try again.".to_string();
    let mut builder = app.updater_builder().timeout(Duration::from_secs(20));
    if prefs.beta {
        builder = builder.endpoints(vec![Url::parse(BETA).map_err(|e| e.to_string())?]).map_err(|e| e.to_string())?;
    }
    if let Some(found) = crate::computer::proxy().and_then(|p| Url::parse(&p).ok()) {
        builder = builder.proxy(found);
    }
    builder.build().map_err(|e| e.to_string())?.check().await.map_err(words)
}

#[tauri::command]
pub fn update_state(shell: State<Shell>) -> News {
    shell.updates.news()
}

#[tauri::command(async)]
pub fn update_check(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    shell.updates.check(&app, true)
}

#[tauri::command(async)]
pub fn update_download(app: AppHandle, shell: State<Shell>) {
    shell.updates.download(&app);
}

#[tauri::command(async)]
pub fn update_install(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    shell.updates.install(&app, true)
}

#[tauri::command]
pub fn update_at_close(app: AppHandle, shell: State<Shell>, on: bool) {
    shell.updates.change(&app, |i| i.news.at_close = on);
}

#[tauri::command]
pub fn update_skip(app: AppHandle, shell: State<Shell>) -> Result<Prefs, String> {
    let version = shell.updates.news().version;
    shell.updates.change(&app, |i| {
        i.news = News { state: "none".into(), checked: i.news.checked, ..Default::default() };
        i.bytes = None;
        i.update = None;
    });
    shell.change_prefs(|old| Ok(Prefs { skip_version: version, ..old.clone() }))
}
