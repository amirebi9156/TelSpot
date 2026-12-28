//! Saved settings and input checks (no Tauri types here, so they are easy to test).
use std::{fs, path::Path};

use reqwest::Url;
use serde::{Deserialize, Serialize};

#[derive(Default, Clone, Serialize, Deserialize)]
pub struct Config {
    /// Origin of the user's bot web player, e.g. `http://host:8088`.
    #[serde(default)]
    pub server: String,
    #[serde(default)]
    pub proxy: String,
}

impl Config {
    pub fn load(path: &Path) -> Self {
        fs::read(path)
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_default()
    }

    pub fn save(&self, path: &Path) -> Result<(), String> {
        if let Some(dir) = path.parent() {
            fs::create_dir_all(dir).map_err(|e| e.to_string())?;
        }
        let json = serde_json::to_vec(self).map_err(|e| e.to_string())?;
        fs::write(path, json).map_err(|e| e.to_string())
    }
}

/// Empty means "use the system settings". The webview only supports http and socks5.
pub fn parse_proxy(input: &str) -> Result<Option<Url>, String> {
    const HELP: &str = "Proxy must look like socks5://127.0.0.1:10808 or http://127.0.0.1:10809";
    let input = input.trim();
    if input.is_empty() {
        return Ok(None);
    }
    let input = input.replacen("socks5h://", "socks5://", 1);
    let url = Url::parse(&input).map_err(|_| HELP.to_string())?;
    let scheme_ok = matches!(url.scheme(), "http" | "socks5");
    // `Url` hides default ports, so look for the port in the text itself.
    let has_port = input
        .trim_end_matches('/')
        .rsplit_once(':')
        .is_some_and(|(_, p)| p.parse::<u16>().is_ok());
    if !scheme_ok || url.host_str().is_none() || !has_port {
        return Err(HELP.into());
    }
    Ok(Some(url))
}

pub fn parse_link(input: &str) -> Result<Url, String> {
    let url = Url::parse(input.trim())
        .map_err(|_| "That is not a link. Paste the whole address.".to_string())?;
    let has_token = url.query_pairs().any(|(k, v)| k == "t" && !v.is_empty());
    if !matches!(url.scheme(), "http" | "https") || !has_token {
        return Err("This is not a player link. Send /player to the bot and copy the \"Open the player\" link.".into());
    }
    Ok(url)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn proxy() {
        assert!(parse_proxy("  ").unwrap().is_none());
        assert!(parse_proxy("socks5://127.0.0.1:10808").unwrap().is_some());
        assert_eq!(parse_proxy("socks5h://127.0.0.1:1").unwrap().unwrap().scheme(), "socks5");
        assert!(parse_proxy("http://127.0.0.1:80").unwrap().is_some());
        assert!(parse_proxy("127.0.0.1:10808").is_err());
        assert!(parse_proxy("socks5://127.0.0.1").is_err());
        assert!(parse_proxy("socks4://127.0.0.1:1080").is_err());
    }

    #[test]
    fn link() {
        assert!(parse_link("http://host:8088/login?t=abc").is_ok());
        assert!(parse_link("http://host:8088/login").is_err());
        assert!(parse_link("file:///x?t=1").is_err());
        assert!(parse_link("hello").is_err());
    }
}
