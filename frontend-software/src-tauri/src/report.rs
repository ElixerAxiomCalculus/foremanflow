use std::path::Path;

use tauri::{AppHandle, State};
use tauri_plugin_dialog::DialogExt;

use crate::computer::{computer, Computer};
use crate::Shell;

const LINES: usize = 120;

fn tail(path: &Path) -> Vec<String> {
    let bytes = std::fs::read(path).unwrap_or_default();
    let from = bytes.len().saturating_sub(200_000);
    String::from_utf8_lossy(&bytes[from..]).lines().map(str::to_string).collect()
}

/// Letters that are part of a code, never of a sentence.
fn word(text: &str) -> bool {
    !text.is_empty() && text.len() < 60 && text.bytes().all(|b| b.is_ascii_alphanumeric() || b"_.#-".contains(&b))
}

/// Keeps the kind of an event and drops everything that could name a company, a figure or a key.
fn safe_line(line: &str) -> Option<String> {
    let line = line.trim_end();
    if let Ok(row) = serde_json::from_str::<serde_json::Value>(line) {
        // An event is a fixed word of the program; other fields can hold text of the user.
        let kept: Vec<String> = ["timestamp", "level", "component", "event", "agent", "model", "code"]
            .iter()
            .filter_map(|name| row[*name].as_str().map(|v| (name, v)))
            .filter(|(name, v)| **name == "timestamp" && v.len() < 40 || word(v))
            .map(|(_, v)| v.to_string())
            .collect();
        return (!kept.is_empty()).then(|| kept.join(" "));
    }
    if let Some((_, rest)) = line.split_once(" - \"") {
        // A request: only its kind, the first part of its path and the status.
        let (request, status) = rest.split_once('"')?;
        let mut parts = request.split(' ');
        let (method, path) = (parts.next()?, parts.next()?);
        let first = path.split(['/', '?']).find(|p| !p.is_empty()).unwrap_or("");
        return (word(method) && word(first)).then(|| format!("{method} /{first} {}", status.trim()));
    }
    let bare = line.trim_start();
    if let Some(rest) = bare.strip_prefix("File \"") {
        let (path, rest) = rest.split_once('"')?;
        let file = path.rsplit(['\\', '/']).next()?;
        return Some(format!("  {file}{rest}"));
    }
    // The last line of a fault: its name without its message.
    let name = bare.split(':').next()?;
    let fault = word(name) && (name.ends_with("Error") || name.ends_with("Exception") || name.ends_with("Warning"));
    fault.then(|| name.to_string())
}

fn safe(lines: &[String]) -> String {
    let kept: Vec<String> = lines.iter().filter_map(|l| safe_line(l)).collect();
    kept[kept.len().saturating_sub(LINES)..].join("\r\n")
}

/// The text that the user reads before anything leaves the computer; it is never sent by the app.
#[tauri::command(async)]
pub fn report_text(app: AppHandle, shell: State<Shell>) -> String {
    let logs = shell.folders.logs();
    let setup = serde_json::to_string(&shell.setup.progress()).unwrap_or_default();
    let prefs = shell.prefs();
    let machine: Computer = computer(shell.clone());
    let state = match shell.keeper.state() {
        crate::service::Service::Ready { restarts, .. } => format!("ready, {restarts} restarts"),
        other => serde_json::to_string(&other).unwrap_or_default(),
    };
    [
        format!("ForemanFlow {}", app.package_info().version),
        machine.lines(),
        format!("Size: {}\r\nService: {state}\r\nSetup: {setup}", prefs.size),
        format!("--- service log ---\r\n{}", safe(&tail(&logs.join("backend.log")))),
        format!("--- setup log ---\r\n{}", safe(&tail(&logs.join("setup.log")))),
    ]
    .join("\r\n\r\n")
}

#[tauri::command(async)]
pub fn report_save(app: AppHandle, text: String) -> Result<Option<String>, String> {
    let chosen =
        app.dialog().file().set_file_name("ForemanFlow-problem.txt").add_filter("Text", &["txt"]).blocking_save_file();
    let Some(target) = chosen.and_then(|c| c.into_path().ok()) else { return Ok(None) };
    std::fs::write(&target, text).map_err(|e| e.to_string())?;
    Ok(Some(target.display().to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nothing_of_the_user_stays_in_a_report() {
        let log = [
            r#"{"component": "runner", "agent": "M03.2", "company": "Secret Works Ltd", "event": "agent_bug", "level": "error", "timestamp": "2026-12-28T18:51:24Z"}"#,
            r#"{"event": "Secret Works Ltd sold 118.4", "level": "info"}"#,
            r#"INFO:     127.0.0.1:59021 - "GET /companies/secret-works?name=Secret HTTP/1.1" 200 OK"#,
            r#"  File "C:\Users\Secret Person\AppData\Local\ForemanFlow\backend\app\main.py", line 12, in run"#,
            "ValueError: Secret Works Ltd has 118.4",
            "    value = secret(118.4)",
            "Secret Works Ltd",
        ]
        .map(String::from);
        let text = safe(&log);
        assert!(!text.to_lowercase().contains("secret") && !text.contains("118.4"), "{text}");
        for part in ["agent_bug", "M03.2", "GET /companies 200 OK", "main.py, line 12", "ValueError"] {
            assert!(text.contains(part), "{part} in {text}");
        }
    }
}
