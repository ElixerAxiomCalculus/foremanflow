use std::fs::File;
use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, State};

use crate::folders::Folders;
use crate::job::Job;
use crate::prefs::Prefs;
use crate::Shell;

const START_LIMIT: Duration = Duration::from_secs(180);
const MANY_ENDS: usize = 3;
const MANY_WITHIN: Duration = Duration::from_secs(600);
const LOG_SIZE: u64 = 2_000_000;
/// Taken over from the user's environment. Other names could change the settings of the backend.
const KEEP: [&str; 14] = [
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
];

#[derive(Clone, Debug, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum Service {
    /// Nothing was asked for yet, or the setup is not done.
    Off,
    Starting,
    Ready {
        address: String,
        token: String,
        restarts: usize,
    },
    Stopped {
        reason: &'static str,
        detail: String,
    },
}

#[derive(Default)]
struct Inner {
    /// Raised at each start and stop, so an older watcher knows that it is not wanted any more.
    turn: u64,
    state: Option<Service>,
    job: Option<Job>,
    ends: Vec<Instant>,
}

/// The process, its port and its token.
type Begun = (Child, u16, String);

/// Starts the backend, watches it, and starts it again when it ends by itself.
#[derive(Clone, Default)]
pub struct Keeper(Arc<Mutex<Inner>>);

/// The environment of every program that the app starts.
pub fn clean(command: &mut Command) -> &mut Command {
    command.env_clear();
    for name in KEEP {
        if let Some(value) = std::env::var_os(name) {
            command.env(name, value);
        }
    }
    // Only the folders of Windows itself; nothing that the user or another program added.
    if let Some(root) = std::env::var_os("SYSTEMROOT") {
        let root = Path::new(&root);
        let path = std::env::join_paths([root.join("System32"), root.to_path_buf()]).unwrap_or_default();
        command.env("PATH", path);
    }
    command
}

pub fn python(runtime: &Path) -> std::path::PathBuf {
    runtime.join("Scripts").join("python.exe")
}

/// The environment of the backend, without the parts that change at each start.
pub fn surroundings<'a>(command: &'a mut Command, folders: &Folders, prefs: &Prefs) -> &'a mut Command {
    clean(command)
        .current_dir(&folders.program)
        .env("FOREMANFLOW_DATA_DIR", &folders.root)
        .env("HF_HOME", folders.models(prefs))
        .env("APP_ENV", "installed")
        .env("SMALL_MODELS_ENABLED", if prefs.size == "basic" { "false" } else { "true" })
        .env("OLLAMA_ENABLED", if prefs.size == "qwen" { "true" } else { "false" })
        .env("PYTHONUTF8", "1")
        .env("PYTHONNOUSERSITE", "1")
        // The program folder is not written to.
        .env("PYTHONPYCACHEPREFIX", folders.root.join("cache").join("py"))
}

fn token() -> io::Result<String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|e| io::Error::other(e.to_string()))?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

fn free_port() -> io::Result<u16> {
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
}

/// One small request to the backend on this computer.
pub fn get(port: u16, token: &str, path: &str) -> io::Result<(u16, String)> {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(500))?;
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    write!(
        stream,
        "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\nConnection: close\r\n\r\n"
    )?;
    let mut bytes = Vec::new();
    stream.take(4_000_000).read_to_end(&mut bytes)?;
    let text = String::from_utf8_lossy(&bytes);
    let (head, body) = text.split_once("\r\n\r\n").unwrap_or((&text, ""));
    let status = head.split(' ').nth(1).and_then(|s| s.parse().ok()).unwrap_or(0);
    Ok((status, body.to_string()))
}

/// The log of this start; the one before stays beside it.
pub fn log_file(folder: &Path, name: &str) -> io::Result<File> {
    std::fs::create_dir_all(folder)?;
    let path = folder.join(format!("{name}.log"));
    if path.metadata().map(|m| m.len() > LOG_SIZE).unwrap_or(false) {
        std::fs::rename(&path, folder.join(format!("{name}.old.log")))?;
    }
    File::options().create(true).append(true).open(path)
}

impl Keeper {
    pub fn state(&self) -> Service {
        self.0.lock().unwrap().state.clone().unwrap_or(Service::Off)
    }

    fn set(&self, app: &AppHandle, turn: u64, state: Service) -> bool {
        {
            let mut inner = self.0.lock().unwrap();
            if inner.turn != turn {
                return false;
            }
            inner.state = Some(state);
        }
        // The page asks for the state itself, so the token is in no event.
        let _ = app.emit("service", ());
        true
    }

    /// Ends the backend and everything that it started.
    pub fn stop(&self) {
        let mut inner = self.0.lock().unwrap();
        inner.turn += 1;
        inner.job = None;
        inner.state = Some(Service::Off);
    }

    pub fn start(&self, app: &AppHandle) {
        let turn = {
            let mut inner = self.0.lock().unwrap();
            inner.turn += 1;
            inner.job = None;
            inner.ends.clear();
            inner.state = Some(Service::Starting);
            inner.turn
        };
        let (keeper, app) = (self.clone(), app.clone());
        std::thread::spawn(move || {
            while let Some(state) = keeper.round(&app, turn) {
                let again = matches!(state, Service::Starting);
                if let Service::Stopped { reason, .. } = &state {
                    if crate::back::after_failure(&app, reason) {
                        return;
                    }
                }
                if !keeper.set(&app, turn, state) || !again {
                    return;
                }
            }
        });
    }

    /// One life of the backend. Gives the state after its end, or nothing when it was stopped on purpose.
    fn round(&self, app: &AppHandle, turn: u64) -> Option<Service> {
        let stopped = |reason, detail: String| Some(Service::Stopped { reason, detail });
        let (mut child, port, token) = match self.launch(app, turn) {
            Ok(Some(found)) => found,
            Ok(None) => return None,
            Err((reason, detail)) => return stopped(reason, detail),
        };
        let begun = Instant::now();
        loop {
            if let Ok(Some(status)) = child.try_wait() {
                return self.ended(turn, status.code());
            }
            if matches!(get(port, &token, "/health"), Ok((200, _))) {
                break;
            }
            if begun.elapsed() > START_LIMIT {
                self.close_job(turn);
                return stopped("slow", "It did not answer within three minutes".into());
            }
            std::thread::sleep(Duration::from_millis(150));
        }
        let restarts = self.0.lock().unwrap().ends.len();
        let address = format!("http://127.0.0.1:{port}");
        if !self.set(app, turn, Service::Ready { address, token, restarts }) {
            return None;
        }
        crate::back::ready(app);
        let status = child.wait().ok();
        self.ended(turn, status.and_then(|s| s.code()))
    }

    fn close_job(&self, turn: u64) {
        let mut inner = self.0.lock().unwrap();
        if inner.turn == turn {
            inner.job = None;
        }
    }

    fn launch(&self, app: &AppHandle, turn: u64) -> Result<Option<Begun>, (&'static str, String)> {
        let shell = app.state::<Shell>();
        let prefs = shell.prefs();
        let program = python(&shell.folders.runtime(&prefs).map_err(|e| ("runtime", e))?);
        let checked = crate::setup::marker(&shell.folders.runtime(&prefs).map_err(|e| ("runtime", e))?);
        if !program.exists() || !checked.exists() {
            return Err(("runtime", String::new()));
        }
        let fault = |e: io::Error| ("start", e.to_string());
        let (port, token) = (free_port().map_err(fault)?, token().map_err(fault)?);
        let log = log_file(&shell.folders.logs(), "backend").map_err(fault)?;
        let mut command = Command::new(program);
        surroundings(&mut command, &shell.folders, &prefs)
            .args(["-m", "app.main"])
            .env("API_PORT", port.to_string())
            .env("API_TOKEN", &token)
            .env("ALLOWED_ORIGINS", crate::origin())
            .stdin(Stdio::null())
            .stdout(log.try_clone().map_err(fault)?)
            .stderr(log);
        let job = Job::new().map_err(fault)?;
        let mut inner = self.0.lock().unwrap();
        if inner.turn != turn {
            return Ok(None);
        }
        let child = job.spawn(&mut command).map_err(fault)?;
        inner.job = Some(job);
        Ok(Some((child, port, token)))
    }

    fn ended(&self, turn: u64, code: Option<i32>) -> Option<Service> {
        let mut inner = self.0.lock().unwrap();
        if inner.turn != turn {
            return None;
        }
        // Workers of a dead backend go with it.
        inner.job = None;
        let detail = code.map(|c| format!("It ended with code {c}")).unwrap_or_default();
        let reason = match code {
            Some(20) => "newer_database",
            Some(21) => "migration",
            Some(22) => "damaged_database",
            _ => {
                let now = Instant::now();
                inner.ends.retain(|t| now.duration_since(*t) < MANY_WITHIN);
                inner.ends.push(now);
                if inner.ends.len() < MANY_ENDS {
                    return Some(Service::Starting);
                }
                "ended"
            }
        };
        Some(Service::Stopped { reason, detail })
    }

    /// True while a run is moving; a run that waits for an approval loses nothing.
    pub fn busy(&self) -> bool {
        let Service::Ready { address, token, .. } = self.state() else { return false };
        let port = address.rsplit(':').next().and_then(|p| p.parse().ok()).unwrap_or(0);
        ["queued", "running", "resuming"].iter().any(|status| {
            get(port, &token, &format!("/runs?status={status}&limit=1"))
                .ok()
                .and_then(|(_, body)| serde_json::from_str::<serde_json::Value>(&body).ok())
                .is_some_and(|v| v["total"].as_u64().unwrap_or(0) > 0)
        })
    }
}

#[tauri::command]
pub fn service(shell: State<Shell>) -> Service {
    shell.keeper.state()
}

#[tauri::command]
pub fn service_restart(app: AppHandle, shell: State<Shell>) {
    shell.keeper.start(&app);
}

/// Puts the newest good backup of the databases back and starts again.
#[tauri::command(async)]
pub fn service_restore(app: AppHandle, shell: State<Shell>) -> Result<String, String> {
    shell.keeper.stop();
    let day = recover(&shell.folders, &shell.prefs(), &[])?;
    shell.keeper.start(&app);
    Ok(day)
}

/// Puts a backup back: the newest good one, or with `update` the one from before the last migration.
pub fn recover(folders: &Folders, prefs: &Prefs, words: &[&str]) -> Result<String, String> {
    let mut command = Command::new(python(&folders.runtime(prefs)?));
    surroundings(&mut command, folders, prefs).args(["-m", "app.recover"]).args(words);
    let job = Job::new().map_err(|e| e.to_string())?;
    let done = job
        .spawn(command.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()))
        .and_then(Child::wait_with_output)
        .map_err(|e| e.to_string())?;
    if !done.status.success() {
        return Err("There is no backup that can be used".into());
    }
    Ok(String::from_utf8_lossy(&done.stdout).trim().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tokens_are_long_and_new() {
        let (a, b) = (token().unwrap(), token().unwrap());
        assert!(a.len() == 64 && a != b);
    }

    #[test]
    fn foreign_settings_do_not_reach_the_backend() {
        std::env::set_var("DATABASE_URL", "postgres://elsewhere");
        let mut command = Command::new("cmd");
        clean(&mut command);
        let names: Vec<_> = command.get_envs().map(|(n, _)| n.to_string_lossy().to_uppercase()).collect();
        assert!(names.contains(&"SYSTEMROOT".to_string()) && !names.contains(&"DATABASE_URL".to_string()));
    }

    #[test]
    fn three_ends_in_a_short_time_are_enough() {
        let keeper = Keeper::default();
        assert!(matches!(keeper.ended(0, Some(1)), Some(Service::Starting)));
        assert!(matches!(keeper.ended(0, None), Some(Service::Starting)));
        assert!(matches!(keeper.ended(0, Some(1)), Some(Service::Stopped { reason: "ended", .. })));
        assert!(matches!(keeper.ended(0, Some(20)), Some(Service::Stopped { reason: "newer_database", .. })));
        assert!(keeper.ended(5, Some(1)).is_none());
    }
}
