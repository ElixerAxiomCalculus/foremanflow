use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_opener::OpenerExt;

use crate::computer::{free_bytes, proxy};
use crate::folders::Folders;
use crate::job::Job;
use crate::prefs::Prefs;
use crate::service::{log_file, python, surroundings};
use crate::Shell;

/// What uv writes to the disk for each size, in bytes. Measured with an empty cache.
const PACKAGES: [(&str, u64); 2] = [("basic", 1_800_000_000), ("full", 2_900_000_000)];
const OLLAMA: &str = "http://127.0.0.1:11434";

#[derive(Clone, Debug, Default, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Step {
    #[default]
    Waiting,
    Loading,
    Checking,
    Checked,
    Paused,
    /// Ollama is not there or not running; the user decides.
    NeedsOllama,
    Failed,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Part {
    id: &'static str,
    step: Step,
    done: u64,
    total: u64,
    /// What went wrong, in one or two plain sentences.
    note: String,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Progress {
    running: bool,
    parts: Vec<Part>,
    finished: bool,
    size: String,
}

#[derive(Default)]
struct Inner {
    turn: u64,
    job: Option<Arc<Job>>,
    progress: Progress,
}

#[derive(Clone, Default)]
pub struct Setup(Arc<Mutex<Inner>>);

struct Fault(Step, String);

impl From<String> for Fault {
    fn from(note: String) -> Self {
        Self(Step::Failed, note)
    }
}

pub fn uv(folders: &Folders) -> PathBuf {
    if cfg!(dev) {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("bin").join("uv.exe")
    } else {
        // Beside the installed program, also while an older service is used.
        std::env::current_exe().map(|p| p.with_file_name("uv.exe")).unwrap_or_else(|_| folders.program.join("uv.exe"))
    }
}

/// Written after the check of a runtime, so a half-made one is never started.
pub fn marker(runtime: &Path) -> PathBuf {
    runtime.join("checked.txt")
}

fn parts_of(size: &str) -> Vec<Part> {
    let mut ids = vec!["packages"];
    if size != "basic" {
        ids.push("models");
    }
    if size == "qwen" {
        ids.push("qwen");
    }
    ids.into_iter().map(|id| Part { id, ..Default::default() }).collect()
}

fn models_lock(folders: &Folders) -> String {
    use sha2::{Digest, Sha256};
    let text = std::fs::read(folders.program.join("config").join("models.lock.json")).unwrap_or_default();
    Sha256::digest(text).iter().take(6).map(|b| format!("{b:02x}")).collect()
}

/// True after an update that needs other packages or other models.
pub fn wants(folders: &Folders, prefs: &Prefs) -> bool {
    let runtime = folders.runtime(prefs).is_ok_and(|r| marker(&r).exists());
    let models = std::fs::read_to_string(folders.models(prefs).join("lock.txt")).unwrap_or_default();
    !runtime || (prefs.size != "basic" && folders.old.is_none() && models != models_lock(folders))
}

/// The runtime group that a size needs.
fn group(size: &str) -> &'static str {
    if size == "basic" {
        "basic"
    } else {
        "full"
    }
}

/// Plain words for the messages of uv.
pub fn plain_fault(text: &str) -> String {
    let low = text.to_lowercase();
    let has = |words: &[&str]| words.iter().any(|w| low.contains(w));
    let note = if has(&["no space", "os error 112", "not enough space", "disk full"]) {
        "The disk is full. Free some space, then go on."
    } else if has(&["os error 225", "virus", "os error 5)", "access is denied", "os error 32"]) {
        "Windows did not let a file be written. A virus scanner may hold it. Try again. If it stays, ask the people who look after this computer to allow ForemanFlow."
    } else if has(&["407", "proxy"]) {
        "The proxy of your network did not let the download through. Ask the people who look after it to allow pypi.org, files.pythonhosted.org, download.pytorch.org and github.com."
    } else if has(&["certificate", "unknownissuer"]) {
        "The secure connection was not trusted. The clock of the computer may be wrong, or a filter of your network reads the connection."
    } else if has(&["hash mismatch"]) {
        "A file arrived damaged. Try again."
    } else if has(&[
        "dns error",
        "connect",
        "timed out",
        "timeout",
        "network",
        "error sending request",
        "failed to fetch",
        "failed to download",
    ]) {
        "The internet connection was lost. What is already here stays; go on when the connection is back."
    } else {
        "This part could not be prepared. Try again, or use Repair in the settings."
    };
    note.to_string()
}

impl Setup {
    pub fn progress(&self) -> Progress {
        self.0.lock().unwrap().progress.clone()
    }

    fn change(&self, app: &AppHandle, turn: u64, id: &str, change: impl FnOnce(&mut Part)) -> bool {
        {
            let mut inner = self.0.lock().unwrap();
            if inner.turn != turn {
                return false;
            }
            if let Some(part) = inner.progress.parts.iter_mut().find(|p| p.id == id) {
                change(part);
            }
        }
        let _ = app.emit("setup", ());
        true
    }

    pub fn pause(&self, app: &AppHandle) {
        {
            let mut inner = self.0.lock().unwrap();
            inner.turn += 1;
            inner.job = None;
            inner.progress.running = false;
            for part in &mut inner.progress.parts {
                if matches!(part.step, Step::Loading | Step::Checking) {
                    part.step = Step::Paused;
                }
            }
        }
        let _ = app.emit("setup", ());
    }

    pub fn start(&self, app: &AppHandle, size: String, repair: bool) -> Result<(), String> {
        let job = Arc::new(Job::new().map_err(|e| e.to_string())?);
        let turn = {
            let mut inner = self.0.lock().unwrap();
            if inner.progress.running {
                return Ok(());
            }
            inner.turn += 1;
            inner.job = Some(job.clone());
            // Numbers of a paused part stay on the screen.
            let old = std::mem::take(&mut inner.progress.parts);
            let mut parts = parts_of(&size);
            for part in &mut parts {
                if let Some(before) = old.iter().find(|p| p.id == part.id) {
                    (part.done, part.total) = (before.done, before.total);
                }
            }
            inner.progress = Progress { running: true, parts, finished: false, size: size.clone() };
            inner.turn
        };
        let (setup, app) = (self.clone(), app.clone());
        std::thread::spawn(move || {
            let work = Work { setup: &setup, app: &app, turn, job: &job, size: &size, repair };
            work.run();
        });
        Ok(())
    }
}

struct Work<'a> {
    setup: &'a Setup,
    app: &'a AppHandle,
    turn: u64,
    job: &'a Job,
    size: &'a str,
    repair: bool,
}

impl Work<'_> {
    fn run(&self) {
        let ids: Vec<_> = self.setup.progress().parts.iter().map(|p| p.id).collect();
        let mut good = true;
        for id in ids {
            self.set(id, |p| {
                p.step = Step::Loading;
                p.note.clear();
            });
            let done = match id {
                "packages" => self.packages(),
                "models" => self.python("models", if self.repair { "repair" } else { "models" }),
                _ => self.qwen(),
            };
            match done {
                Ok(()) => self.set(id, |p| {
                    p.step = Step::Checked;
                    p.done = p.total;
                }),
                Err(Fault(step, note)) => {
                    good = false;
                    if !self.set(id, |p| (p.step, p.note) = (step, note)) {
                        return;
                    }
                    // The last part is not needed by the others, the first one is.
                    break;
                }
            };
        }
        let size = self.size.to_string();
        {
            let mut inner = self.setup.0.lock().unwrap();
            if inner.turn != self.turn {
                return;
            }
            inner.job = None;
            inner.progress.running = false;
            inner.progress.finished = good;
        }
        if good {
            let shell = self.app.state::<Shell>();
            let _ = shell.change_prefs(|old| Ok(Prefs { size, ..old.clone() }));
            // A service that works already is only started again when it may stop.
            if !shell.keeper.busy() {
                shell.keeper.start(self.app);
            }
        }
        let _ = self.app.emit("setup", ());
    }

    fn set(&self, id: &str, change: impl FnOnce(&mut Part)) -> bool {
        self.setup.change(self.app, self.turn, id, change)
    }

    fn spawn(&self, command: &mut Command) -> Result<Child, Fault> {
        self.job.spawn(command).map_err(|e| Fault(Step::Failed, plain_fault(&e.to_string())))
    }

    /// Python and the packages of the lock file, in their own folder, checked before they are used.
    fn packages(&self) -> Result<(), Fault> {
        let shell = self.app.state::<Shell>();
        let (folders, mut prefs) = (&shell.folders, shell.prefs());
        prefs.size = self.size.to_string();
        let runtime = folders.runtime(&prefs)?;
        let wanted = group(self.size);
        let checked = std::fs::read_to_string(marker(&runtime)).unwrap_or_default();
        if (checked == wanted || checked == "full") && !self.repair {
            return Ok(());
        }
        // Windows does not let a program file be replaced while it runs.
        shell.keeper.stop();
        let _ = self.app.emit("service", ());
        let _ = std::fs::remove_file(marker(&runtime));
        if self.repair && runtime.exists() {
            std::fs::remove_dir_all(&runtime).map_err(|e| plain_fault(&e.to_string()))?;
        }
        let total = PACKAGES.iter().find(|(s, _)| *s == wanted).map_or(0, |(_, b)| *b);
        self.set("packages", |p| p.total = total);
        let before = self.setup.progress().parts.iter().find(|p| p.id == "packages").map_or(0, |p| p.done);
        if free_bytes(&runtime) < total.saturating_sub(before) + 500_000_000 {
            return Err(Fault(Step::Failed, plain_fault("no space")));
        }
        let log = log_file(&folders.logs(), "setup").map_err(|e| plain_fault(&e.to_string()))?;
        let mut command = Command::new(uv(folders));
        crate::service::clean(&mut command)
            .args(["sync", "--frozen", "--no-build", "--no-default-groups", "--python", "3.12", "--system-certs"])
            .current_dir(&folders.program)
            .env("UV_PROJECT_ENVIRONMENT", &runtime)
            .env("UV_CACHE_DIR", folders.heavy(&prefs).join("cache").join("uv"))
            .env("UV_PYTHON_INSTALL_DIR", folders.heavy(&prefs).join("python"))
            .env("UV_PYTHON_PREFERENCE", "only-managed")
            .env("UV_NO_PROGRESS", "1")
            .env("NO_COLOR", "1")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::piped());
        if wanted == "full" {
            command.args(["--group", "models"]);
        }
        if self.repair {
            command.arg("--reinstall");
        }
        network(&mut command);
        let mut child = self.spawn(&mut command)?;
        let mut errors = child.stderr.take().ok_or_else(|| "no output".to_string())?;
        let reader = std::thread::spawn(move || {
            let mut text = String::new();
            let _ = errors.read_to_string(&mut text);
            text
        });
        let start = self.job.written();
        let status = loop {
            if let Ok(Some(status)) = child.try_wait() {
                break status;
            }
            let done = before + self.job.written().saturating_sub(start);
            // The size is a measured one, so the last bit is only shown after the check.
            if !self.set("packages", |p| p.done = p.done.max(done.min(total / 100 * 98))) {
                return Err(Fault(Step::Paused, String::new()));
            }
            std::thread::sleep(Duration::from_millis(400));
        };
        let text = reader.join().unwrap_or_default();
        keep_lines(&log, &text);
        if !status.success() {
            return Err(Fault(Step::Failed, plain_fault(&text)));
        }
        self.set("packages", |p| p.step = Step::Checking);
        let mut command = Command::new(python(&runtime));
        surroundings(&mut command, folders, &prefs)
            .args(["-W", "ignore", "-m", "app.selfcheck", wanted])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(log.try_clone().map_err(|e| plain_fault(&e.to_string()))?);
        let status = self.spawn(&mut command)?.wait().map_err(|e| plain_fault(&e.to_string()))?;
        if !status.success() {
            return Err(Fault(
                Step::Failed,
                "The packages are here, but they did not pass their check. Use Repair in the settings, or try again."
                    .into(),
            ));
        }
        std::fs::write(marker(&runtime), wanted).map_err(|e| Fault(Step::Failed, plain_fault(&e.to_string())))
    }

    /// Runs one download of `app.fetch` and follows its lines.
    fn python(&self, id: &str, word: &str) -> Result<(), Fault> {
        let shell = self.app.state::<Shell>();
        let mut prefs = shell.prefs();
        prefs.size = self.size.to_string();
        let mut last = None;
        let told = follow(self.job, &shell.folders, &prefs, &[word], |line| {
            if let (Some(done), Some(total)) = (line["done"].as_u64(), line["total"].as_u64()) {
                let step = if line["state"] == "checking" { Step::Checking } else { Step::Loading };
                self.set(id, |p| (p.done, p.total, p.step) = (done, total, step));
            }
            if line["ok"] == true || line["error"].is_string() {
                last = Some(line);
            }
        });
        told?;
        match last {
            Some(line) if line["ok"] == true => {
                if id == "models" {
                    let _ = std::fs::write(shell.folders.models(&prefs).join("lock.txt"), models_lock(&shell.folders));
                }
                Ok(())
            }
            Some(line) if line["error"] == "ollama_off" => Err(Fault(Step::NeedsOllama, String::new())),
            Some(line) => Err(Fault(Step::Failed, line["message"].as_str().unwrap_or_default().into())),
            None => Err(Fault(Step::Failed, plain_fault(""))),
        }
    }

    fn qwen(&self) -> Result<(), Fault> {
        if !ollama_answers() {
            return Err(Fault(Step::NeedsOllama, String::new()));
        }
        self.python("qwen", "qwen")
    }
}

/// The proxy of Windows, or the one that the user set by hand.
fn network(command: &mut Command) {
    for name in ["HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE"] {
        if let Some(value) = std::env::var_os(name) {
            command.env(name, value);
        }
    }
    if std::env::var_os("HTTPS_PROXY").is_none() {
        if let Some(found) = proxy() {
            command.env("HTTPS_PROXY", &found).env("HTTP_PROXY", found).env("NO_PROXY", "127.0.0.1,localhost");
        }
    }
}

fn keep_lines(mut log: &std::fs::File, text: &str) {
    use std::io::Write;
    let _ = log.write_all(text.as_bytes());
}

/// Runs `app.fetch` and gives every JSON line to `then`.
fn follow(
    job: &Job,
    folders: &Folders,
    prefs: &Prefs,
    words: &[&str],
    mut then: impl FnMut(serde_json::Value),
) -> Result<(), String> {
    let log = log_file(&folders.logs(), "setup").map_err(|e| plain_fault(&e.to_string()))?;
    let mut command = Command::new(python(&folders.runtime(prefs)?));
    surroundings(&mut command, folders, prefs)
        .args(["-m", "app.fetch"])
        .args(words)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(log);
    network(&mut command);
    let mut child = job.spawn(&mut command).map_err(|e| plain_fault(&e.to_string()))?;
    let out = child.stdout.take().ok_or("no output")?;
    for line in BufReader::new(out).lines().map_while(Result::ok) {
        if let Ok(value) = serde_json::from_str(&line) {
            then(value);
        }
    }
    let _ = child.wait();
    Ok(())
}

/// True when an Ollama on this computer answers; it is only asked, never changed.
fn ollama_answers() -> bool {
    let port = OLLAMA.rsplit(':').next().and_then(|p| p.parse().ok()).unwrap_or(11434);
    matches!(crate::service::get(port, "", "/api/version"), Ok((200, _)))
}

fn ollama_place() -> Option<PathBuf> {
    let place = PathBuf::from(std::env::var_os("LOCALAPPDATA")?).join(r"Programs\Ollama\ollama app.exe");
    place.exists().then_some(place)
}

#[tauri::command]
pub fn setup_state(shell: State<Shell>) -> Progress {
    shell.setup.progress()
}

#[tauri::command]
pub fn setup_start(app: AppHandle, shell: State<Shell>, size: String, repair: bool) -> Result<(), String> {
    if !["basic", "full", "qwen"].contains(&size.as_str()) {
        return Err("There is no such size".into());
    }
    if shell.keeper.busy() {
        return Err("A run is still moving. Wait for its end, or stop it first.".into());
    }
    shell.setup.start(&app, size, repair)
}

#[tauri::command]
pub fn setup_pause(app: AppHandle, shell: State<Shell>) {
    shell.setup.pause(&app);
}

/// `running`, `installed` or `missing`.
#[tauri::command(async)]
pub fn ollama_state() -> &'static str {
    if ollama_answers() {
        "running"
    } else if ollama_place().is_some() {
        "installed"
    } else {
        "missing"
    }
}

/// Opens the user's own Ollama, as a click in the Start menu would.
#[tauri::command(async)]
pub fn ollama_open(app: AppHandle) -> Result<(), String> {
    let place = ollama_place().ok_or("Ollama is not installed")?;
    app.opener().open_path(place.to_string_lossy(), None::<&str>).map_err(|e| e.to_string())
}

/// Fetches the official installer, checks who signed it, and lets the user go through it.
#[tauri::command(async)]
pub fn ollama_install(app: AppHandle, shell: State<Shell>) -> Result<(), String> {
    let prefs = shell.prefs();
    let folder = shell.folders.heavy(&prefs).join("cache");
    let job = Job::new().map_err(|e| e.to_string())?;
    let mut last = serde_json::Value::Null;
    follow(&job, &shell.folders, &prefs, &["ollama", &folder.to_string_lossy()], |line| {
        let _ = app.emit("ollama", &line);
        last = line;
    })?;
    if last["ok"] != true {
        return Err(last["message"].as_str().unwrap_or("The installer could not be fetched").into());
    }
    let path = last["path"].as_str().ok_or("no installer")?;
    app.opener().open_path(path, None::<&str>).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_size_has_its_parts() {
        let ids = |s| parts_of(s).iter().map(|p| p.id).collect::<Vec<_>>();
        assert_eq!(ids("basic"), ["packages"]);
        assert_eq!(ids("full"), ["packages", "models"]);
        assert_eq!(ids("qwen"), ["packages", "models", "qwen"]);
    }

    #[test]
    fn faults_are_plain_sentences() {
        for (text, word) in [
            ("There is not enough space on the disk. (os error 112)", "disk is full"),
            ("Access is denied. (os error 5)", "virus scanner"),
            ("error sending request for url: dns error", "internet connection"),
            ("Hash mismatch for `x`", "damaged"),
            ("tunnel error: 407 Proxy Authentication Required", "proxy"),
            ("invalid peer certificate: UnknownIssuer", "not trusted"),
            ("something new", "Repair"),
        ] {
            assert!(plain_fault(text).contains(word), "{text}");
        }
    }
}
