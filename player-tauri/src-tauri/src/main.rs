// No console window behind the app on Windows release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod config;

use std::{path::PathBuf, time::Duration};

use config::{parse_link, parse_proxy, Config};
use reqwest::Url;
use tauri::{
    webview::NewWindowResponse, AppHandle, Manager, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder,
};

/// The page cannot call the app, so Ctrl+Shift+S navigates to this fake host and we catch it.
const RESET_HOST: &str = "telspot-reset.invalid";

const SHORTCUTS: &str = r#"
addEventListener('keydown', (e) => {
  if (!e.ctrlKey) return;
  if (e.code === 'KeyR' && !e.shiftKey) { e.preventDefault(); location.reload(); }
  if (e.code === 'KeyS' && e.shiftKey) { e.preventDefault(); location.href = 'https://telspot-reset.invalid/'; }
}, true);
"#;

fn config_path(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(app.path().app_config_dir().map_err(|e| e.to_string())?.join("config.json"))
}

fn load_config(app: &AppHandle) -> Config {
    config_path(app).map(|p| Config::load(&p)).unwrap_or_default()
}

fn is_local(url: &Url) -> bool {
    url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost")
}

fn setup_url(error: Option<&str>) -> Url {
    let base = if cfg!(windows) { "http://tauri.localhost/setup.html" } else { "tauri://localhost/setup.html" };
    let mut url = Url::parse(base).expect("constant URL");
    if let Some(e) = error {
        url.query_pairs_mut().append_pair("err", e);
    }
    url
}

/// Any HTTP answer counts: we only need to know the server can be reached.
async fn check_reachable(server: &str, proxy: Option<&Url>) -> Result<(), String> {
    let fail = |e: reqwest::Error| format!("Cannot reach the server ({e}). Check the address or your connection.");
    let mut builder = reqwest::Client::builder().timeout(Duration::from_secs(15));
    if let Some(p) = proxy {
        // socks5h: let the proxy resolve the name.
        let p = p.as_str().replacen("socks5://", "socks5h://", 1);
        builder = builder.proxy(reqwest::Proxy::all(p).map_err(fail)?);
    }
    builder.build().map_err(fail)?.get(server).send().await.map_err(fail)?;
    Ok(())
}

/// Only the bundled setup page may call commands.
fn ensure_local(window: &WebviewWindow) -> Result<(), String> {
    match window.url() {
        Ok(url) if is_local(&url) => Ok(()),
        _ => Err("not allowed".into()),
    }
}

#[tauri::command]
fn get_proxy(window: WebviewWindow) -> Result<String, String> {
    ensure_local(&window)?;
    Ok(load_config(window.app_handle()).proxy)
}

#[tauri::command]
async fn connect(window: WebviewWindow, link: String, proxy: String) -> Result<(), String> {
    ensure_local(&window)?;
    let app = window.app_handle().clone();
    let link = parse_link(&link)?;
    let proxy_url = parse_proxy(&proxy)?;
    let origin = link.origin().ascii_serialization();
    check_reachable(&origin, proxy_url.as_ref()).await?;

    let old = load_config(&app);
    let new = Config { server: origin, proxy: proxy.trim().to_string() };
    new.save(&config_path(&app)?)?;

    if old.proxy != new.proxy {
        // The webview takes its proxy only when it is created, so start again.
        // The login token is kept for that one start.
        std::fs::write(pending_path(&app)?, link.as_str()).map_err(|e| e.to_string())?;
        app.request_restart();
        return Ok(());
    }
    window.navigate(link).map_err(|e| e.to_string())
}

fn pending_path(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(config_path(app)?.with_file_name("pending-login"))
}

/// Forget the server and its cookies, then show the setup page.
fn reset(app: &AppHandle) {
    let Some(window) = app.get_webview_window("main") else { return };
    if let Ok(path) = config_path(app) {
        let mut c = Config::load(&path);
        c.server.clear();
        let _ = c.save(&path);
    }
    let _ = window.clear_all_browsing_data();
    let _ = window.navigate(setup_url(None));
}

fn create_window(app: &AppHandle) -> Result<(), Box<dyn std::error::Error>> {
    let config = load_config(app);
    let proxy = parse_proxy(&config.proxy).unwrap_or(None);

    // A login link saved just before a restart (used once).
    let pending = pending_path(app).ok().and_then(|p| {
        let link = std::fs::read_to_string(&p).ok();
        let _ = std::fs::remove_file(&p);
        link.and_then(|l| parse_link(&l).ok())
    });
    let server = Url::parse(&config.server).ok();
    let start = match pending.or(server) {
        Some(url) => WebviewUrl::External(url),
        None => WebviewUrl::App("setup.html".into()),
    };

    let nav_app = app.clone();
    let mut builder = WebviewWindowBuilder::new(app, "main", start)
        .title("Tel Spot Player")
        .inner_size(1280.0, 800.0)
        .min_inner_size(900.0, 600.0)
        .initialization_script(SHORTCUTS)
        .on_navigation(move |url| {
            if url.host_str() == Some(RESET_HOST) {
                let app = nav_app.clone();
                tauri::async_runtime::spawn(async move { reset(&app) });
                return false;
            }
            let server = load_config(&nav_app).server;
            is_local(url) || url.scheme() == "about" || url.origin().ascii_serialization() == server
        })
        .on_new_window(|url, _| {
            if url.scheme() == "https" {
                let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
            }
            NewWindowResponse::Deny
        });
    if let Some(p) = proxy.clone() {
        builder = builder.proxy_url(p);
    }
    #[cfg(windows)]
    {
        // These args replace the defaults, so the default --disable-features is repeated,
        // and the proxy has to be passed here too.
        let mut args = String::from("--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --autoplay-policy=no-user-gesture-required");
        if let Some(p) = &proxy {
            args.push_str(&format!(" --proxy-server={}", p.as_str().trim_end_matches('/')));
        }
        builder = builder.additional_browser_args(&args);
    }
    let window = builder.build()?;

    if !config.server.is_empty() {
        tauri::async_runtime::spawn(async move {
            if let Err(e) = check_reachable(&config.server, proxy.as_ref()).await {
                let _ = window.navigate(setup_url(Some(&e)));
            }
        });
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![connect, get_proxy])
        .setup(|app| create_window(app.handle()))
        .run(tauri::generate_context!())
        .expect("failed to start Tel Spot Player");
}
