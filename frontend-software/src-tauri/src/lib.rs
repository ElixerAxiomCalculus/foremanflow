#[cfg(not(windows))]
compile_error!("ForemanFlow is made for Windows");

mod back;
mod computer;
mod data;
mod folders;
mod job;
mod links;
mod prefs;
mod report;
mod service;
mod setup;
mod updates;

use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, State, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_notification::NotificationExt;

use folders::Folders;
use prefs::Prefs;
use service::Keeper;
use setup::Setup;
use updates::Updates;

/// Everything that the commands share.
pub struct Shell {
    pub folders: Folders,
    pub keeper: Keeper,
    pub setup: Setup,
    pub updates: Updates,
    prefs: prefs::Held,
    /// The page has shown its question about closing.
    asked: AtomicBool,
}

impl Shell {
    pub fn prefs(&self) -> Prefs {
        self.prefs.lock().unwrap().clone()
    }

    pub fn change_prefs(&self, change: impl FnOnce(&Prefs) -> Result<Prefs, String>) -> Result<Prefs, String> {
        let mut held = self.prefs.lock().unwrap();
        let new = change(&held)?;
        new.write(&self.folders.user)?;
        *held = new.clone();
        Ok(new)
    }
}

/// The only page that the backend answers to.
pub fn origin() -> &'static str {
    if cfg!(dev) {
        "http://localhost:3200"
    } else {
        "http://tauri.localhost"
    }
}

fn show(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
    if let Some(tray) = app.tray_by_id("main") {
        let _ = tray.set_visible(false);
    }
}

/// Ends the backend first, then the app.
fn quit(app: &AppHandle) {
    let shell = app.state::<Shell>();
    shell.setup.pause(app);
    shell.updates.closing(app);
    shell.keeper.stop();
    app.exit(0);
}

/// Closing asks first while a run is moving. A page that does not answer cannot keep the window open.
fn closing(app: AppHandle) {
    std::thread::spawn(move || {
        let shell = app.state::<Shell>();
        if !shell.keeper.busy() {
            return quit(&app);
        }
        shell.asked.store(false, Ordering::SeqCst);
        let _ = app.emit("closing", ());
        std::thread::sleep(Duration::from_secs(4));
        if !shell.asked.load(Ordering::SeqCst) {
            quit(&app);
        }
    });
}

/// `asked` when the question is on the screen, then `stay`, `tray` or `stop`.
#[tauri::command]
fn leave(app: AppHandle, shell: State<Shell>, choice: String) -> Result<(), String> {
    shell.asked.store(true, Ordering::SeqCst);
    match choice.as_str() {
        "asked" | "stay" => {}
        "tray" => {
            if let Some(tray) = app.tray_by_id("main") {
                tray.set_visible(true).map_err(|e| e.to_string())?;
            }
            if let Some(window) = app.get_webview_window("main") {
                window.hide().map_err(|e| e.to_string())?;
            }
        }
        "stop" => quit(&app),
        _ => return Err("unknown choice".into()),
    }
    Ok(())
}

/// Shown only when the user agreed and does not look at the window already.
#[tauri::command]
fn notify(app: AppHandle, shell: State<Shell>, title: String, body: String) -> Result<bool, String> {
    let looking = app.get_webview_window("main").is_some_and(|w| w.is_focused().unwrap_or(false));
    if looking || !shell.prefs().notify {
        return Ok(false);
    }
    app.notification().builder().title(title).body(body).show().map_err(|e| e.to_string())?;
    Ok(true)
}

fn make_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open ForemanFlow", true, None::<&str>)?;
    let stop = MenuItem::with_id(app, "quit", "Stop, and continue at the next start", true, None::<&str>)?;
    let mut tray = TrayIconBuilder::with_id("main")
        .tooltip("ForemanFlow is working")
        .menu(&Menu::with_items(app, &[&open, &stop])?)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => show(app),
            _ => quit(app),
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, .. } = event {
                show(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?.set_visible(false)
}

fn make_window(app: &AppHandle, folders: &Folders) -> tauri::Result<()> {
    WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("ForemanFlow")
        .inner_size(1360.0, 860.0)
        .min_inner_size(1024.0, 700.0)
        .center()
        .background_color(tauri::window::Color(0, 0, 0, 255))
        .data_directory(folders.user.join("page"))
        // The window never leaves its own page.
        .on_navigation(|url| url.as_str().starts_with(origin()))
        .build()?;
    Ok(())
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)))
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_opener::Builder::new().open_js_links_on_click(false).build())
        .invoke_handler(tauri::generate_handler![
            service::service,
            service::service_restart,
            service::service_restore,
            prefs::prefs,
            prefs::prefs_save,
            links::open_link,
            computer::computer,
            setup::setup_state,
            setup::setup_start,
            setup::setup_pause,
            setup::ollama_state,
            setup::ollama_open,
            setup::ollama_install,
            data::data_info,
            data::data_open,
            data::data_export,
            data::data_delete,
            data::heavy_choose,
            data::heavy_usual,
            report::report_text,
            report::report_save,
            back::about,
            back::back_use,
            back::back_leave,
            updates::update_state,
            updates::update_check,
            updates::update_download,
            updates::update_install,
            updates::update_at_close,
            updates::update_skip,
            leave,
            notify,
        ])
        .setup(|app| {
            let handle = app.handle();
            let folders = Folders::find(handle)?;
            data::finish_delete(&folders);
            std::fs::create_dir_all(&folders.user)?;
            let prefs = Prefs::read(&folders.user);
            // The keys are entered in the guide while the service already runs.
            let ready = prefs.setup_done || prefs.setup_step > 5;
            let parts = prefs.setup_done && setup::wants(&folders, &prefs);
            let size = prefs.size.clone();
            app.manage(Shell {
                folders: folders.clone(),
                keeper: Keeper::default(),
                setup: Setup::default(),
                updates: Updates::default(),
                prefs: prefs::Held::new(prefs),
                asked: AtomicBool::new(false),
            });
            if ready {
                app.state::<Shell>().keeper.start(handle);
            }
            if parts {
                app.state::<Shell>().setup.start(handle, size, false)?;
            }
            app.state::<Shell>().updates.watch(handle);
            make_tray(handle)?;
            make_window(handle, &folders)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                closing(window.app_handle().clone());
            }
        })
        .run(tauri::generate_context!())
        .expect("ForemanFlow could not start");
}
