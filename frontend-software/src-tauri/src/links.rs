use tauri::AppHandle;
use tauri_plugin_opener::OpenerExt;
use url::Url;

/// Pages that a click may open in the user's browser. The second list belongs to the sources in `sources.yaml`.
const PAGES: [&str; 11] = [
    "github.com",
    "openalex.org",
    "help.openalex.org",
    "developers.epo.org",
    "www.epo.org",
    "comtrade.un.org",
    "uncomtrade.org",
    "shop.un.org",
    "www.sec.gov",
    "ollama.com",
    "learn.microsoft.com",
];
const SOURCES: [&str; 7] = [
    "data.sec.gov",
    "ops.epo.org",
    "api.openalex.org",
    "api.gdeltproject.org",
    "api.worldbank.org",
    "api.gleif.org",
    "comtradeapi.un.org",
];

fn allowed(address: &str) -> Option<Url> {
    let url = Url::parse(address).ok()?;
    let host = url.host_str()?;
    let plain =
        url.scheme() == "https" && url.port().is_none() && url.username().is_empty() && url.password().is_none();
    let ours = host != "github.com" || url.path().to_lowercase().starts_with("/elixeraxiomcalculus/foremanflow");
    (plain && ours && (PAGES.contains(&host) || SOURCES.contains(&host))).then_some(url)
}

#[tauri::command]
pub fn open_link(app: AppHandle, address: String) -> Result<(), String> {
    let url = allowed(&address).ok_or("This address is not on the list that ForemanFlow may open")?;
    app.opener().open_url(url.as_str(), None::<&str>).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::allowed;

    #[test]
    fn only_the_list_opens() {
        for good in [
            "https://github.com/ElixerAxiomCalculus/foremanflow/issues",
            "https://openalex.org/settings/api-key",
            "https://data.sec.gov/api/x.json",
        ] {
            assert!(allowed(good).is_some(), "{good}");
        }
        for bad in [
            "http://openalex.org/",
            "https://github.com/someone/else",
            "https://openalex.org.evil.example/",
            "https://a@openalex.org/",
            "https://openalex.org:8443/",
            "file:///C:/Windows/System32/calc.exe",
            "ms-settings:",
            "C:\\Windows",
        ] {
            assert!(allowed(bad).is_none(), "{bad}");
        }
    }
}
