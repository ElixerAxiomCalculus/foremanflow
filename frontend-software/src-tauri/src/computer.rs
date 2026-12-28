use std::os::windows::ffi::OsStrExt;
use std::path::{Path, PathBuf};

use serde::Serialize;
use tauri::State;
use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
use windows_sys::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
use winreg::enums::{HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};
use winreg::RegKey;

use crate::Shell;

/// What the guide shows about this computer.
#[derive(Debug, Serialize)]
pub struct Computer {
    windows: String,
    /// Windows 10 22H2 or later.
    windows_fits: bool,
    memory_gb: f64,
    cores: usize,
    processor: String,
    graphics: String,
    graphics_gb: f64,
    browser: Option<&'static str>,
    disk: String,
    free_gb: f64,
    suggested: &'static str,
}

impl Computer {
    /// For a problem report; it names no person and no folder.
    pub fn lines(&self) -> String {
        format!(
            "{}\r\nMemory: {:.1} GB, processor: {}, {} threads\r\nGraphics: {}, {:.1} GB\r\nBrowser: {}\r\nFree disk: {:.1} GB",
            self.windows,
            self.memory_gb,
            self.processor,
            self.cores,
            self.graphics,
            self.graphics_gb,
            self.browser.unwrap_or("none"),
            self.free_gb
        )
    }
}

/// Free space that each size needs, with room for the download, in GB. Measured in G7.
pub const NEEDS: [(&str, f64); 3] = [("basic", 3.0), ("full", 11.0), ("qwen", 19.0)];

pub fn memory_gb() -> f64 {
    unsafe {
        let mut status: MEMORYSTATUSEX = std::mem::zeroed();
        status.dwLength = size_of::<MEMORYSTATUSEX>() as u32;
        if GlobalMemoryStatusEx(&raw mut status) == 0 {
            return 0.0;
        }
        status.ullTotalPhys as f64 / f64::from(1 << 30)
    }
}

/// Free space for this user, in bytes. The folder does not have to exist yet.
pub fn free_bytes(folder: &Path) -> u64 {
    let there = folder.ancestors().find(|p| p.exists()).unwrap_or(folder);
    let wide: Vec<u16> = there.as_os_str().encode_wide().chain([0]).collect();
    let mut free = 0u64;
    let done = unsafe { GetDiskFreeSpaceExW(wide.as_ptr(), &raw mut free, std::ptr::null_mut(), std::ptr::null_mut()) };
    if done == 0 {
        0
    } else {
        free
    }
}

fn windows_version() -> (String, bool) {
    let key = RegKey::predef(HKEY_LOCAL_MACHINE).open_subkey(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion");
    let text = |name: &str| key.as_ref().ok().and_then(|k| k.get_value::<String, _>(name).ok()).unwrap_or_default();
    let build: u32 = text("CurrentBuildNumber").parse().unwrap_or(0);
    let name = if build >= 22_000 { "Windows 11" } else { "Windows 10" };
    (format!("{name} {}", text("DisplayVersion")).trim().to_string(), build >= 19_045)
}

/// The graphics card with the most memory of its own, as the drivers report it.
fn graphics() -> (String, f64) {
    const CARDS: &str = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}";
    let Ok(cards) = RegKey::predef(HKEY_LOCAL_MACHINE).open_subkey(CARDS) else { return Default::default() };
    let mut best = (String::new(), 0.0);
    for name in cards.enum_keys().flatten() {
        let Ok(card) = cards.open_subkey(&name) else { continue };
        let Ok(title) = card.get_value::<String, _>("DriverDesc") else { continue };
        let bytes: u64 = card.get_value("HardwareInformation.qwMemorySize").unwrap_or(0);
        let gb = bytes as f64 / f64::from(1 << 30);
        if best.0.is_empty() || gb > best.1 {
            best = (title, gb);
        }
    }
    best
}

fn processor() -> String {
    RegKey::predef(HKEY_LOCAL_MACHINE)
        .open_subkey(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        .and_then(|k| k.get_value::<String, _>("ProcessorNameString"))
        .map(|n| n.trim().to_string())
        .unwrap_or_default()
}

fn browser() -> Option<&'static str> {
    let places =
        [("Chrome", r"Google\Chrome\Application\chrome.exe"), ("Edge", r"Microsoft\Edge\Application\msedge.exe")];
    let roots = ["PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"];
    places.into_iter().find_map(|(name, place)| {
        roots.iter().filter_map(std::env::var_os).any(|r| PathBuf::from(r).join(place).exists()).then_some(name)
    })
}

/// The largest size that the computer runs well and has room for.
fn suggest(memory: f64, graphics: f64, free: f64) -> &'static str {
    let fits = |size: &str| NEEDS.iter().any(|(s, gb)| *s == size && free >= *gb);
    // Windows reports a little less memory than what is built in.
    if memory >= 15.0 && graphics >= 7.5 && fits("qwen") {
        "qwen"
    } else if memory >= 15.0 && fits("full") {
        "full"
    } else {
        "basic"
    }
}

#[tauri::command(async)]
pub fn computer(shell: State<Shell>) -> Computer {
    let (windows, windows_fits) = windows_version();
    let (graphics, graphics_gb) = graphics();
    let heavy = shell.folders.heavy(&shell.prefs());
    let (memory_gb, free_gb) = (memory_gb(), free_bytes(&heavy) as f64 / 1e9);
    Computer {
        windows,
        windows_fits,
        memory_gb,
        cores: std::thread::available_parallelism().map_or(1, usize::from),
        processor: processor(),
        graphics,
        graphics_gb,
        browser: browser(),
        disk: heavy.display().to_string(),
        free_gb,
        suggested: suggest(memory_gb, graphics_gb, free_gb),
    }
}

/// The proxy that the user or the company set in Windows, for the downloads.
pub fn proxy() -> Option<String> {
    let key = RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey(r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        .ok()?;
    let on: u32 = key.get_value("ProxyEnable").unwrap_or(0);
    let server: String = key.get_value("ProxyServer").ok()?;
    if on == 0 {
        return None;
    }
    proxy_of(&server)
}

/// Windows writes either one address or a list such as `http=a:1;https=b:2`.
fn proxy_of(server: &str) -> Option<String> {
    let one = if server.contains('=') {
        let find = |kind: &str| server.split(';').find_map(|p| p.trim().strip_prefix(kind));
        find("https=").or_else(|| find("http="))?
    } else {
        server
    };
    let one = one.trim();
    (!one.is_empty()).then(|| if one.contains("://") { one.to_string() } else { format!("http://{one}") })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_size_fits_the_computer() {
        assert_eq!(suggest(8.0, 8.0, 500.0), "basic");
        assert_eq!(suggest(15.7, 0.0, 500.0), "full");
        assert_eq!(suggest(15.7, 8.0, 500.0), "qwen");
        assert_eq!(suggest(32.0, 8.0, 12.0), "full");
        assert_eq!(suggest(32.0, 8.0, 5.0), "basic");
    }

    #[test]
    fn this_computer_is_read() {
        assert!(memory_gb() > 1.0 && windows_version().1 && !processor().is_empty());
        assert!(free_bytes(Path::new(r"C:\not there\at all")) > 0);
    }

    #[test]
    fn the_proxy_of_windows_is_understood() {
        assert_eq!(proxy_of("proxy.example:8080").as_deref(), Some("http://proxy.example:8080"));
        assert_eq!(proxy_of("http=a:1;https=b:2").as_deref(), Some("http://b:2"));
        assert_eq!(proxy_of("socks=a:1"), None);
        assert_eq!(proxy_of(""), None);
    }
}
