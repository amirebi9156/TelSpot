# Tel Spot Player

A desktop music player for the songs in your Telegram music group (the one the Tel Spot bot fills). It signs in with **your own Telegram account**, shows your groups and their **topics as playlists**, with covers, queue, shuffle/repeat, media keys and an offline cache.

<p align="center"><img src="../docs/player.png" width="85%"><br><sub>Preview with sample data.</sub></p>

## Install (Windows)
1. Open the repo's **Releases** page and download from **Tel Spot Player (Windows)** (built automatically by the *Build player (Windows)* action).
2. Run `TelSpotPlayer-Setup-….exe` (installer) or `TelSpotPlayer-Portable-….exe` (no install).
3. First start: get your own **API ID and hash** at <https://my.telegram.org> → *API development tools*, paste them, then sign in with your phone number and the code Telegram sends you. If Telegram is blocked where you are, open *Proxy* on the first screen (SOCKS5 or MTProxy).

Windows SmartScreen may warn about an unsigned app: *More info → Run anyway*.

## Use
- Pick a group (🗂 = group with topics). Each topic is a playlist. Click a song to play; the queue is that topic.
- `Space` play/pause · `←/→` seek 5 s · `Ctrl+←/→` previous/next · keyboard media keys work.
- Songs are cached (up to ~2 GB) so replays are instant; *Settings* has *Clear cache* and *Sign out*.

## Notes
- It only **reads** the group; it never sends or deletes anything.
- Your API keys and login session are stored encrypted by Windows (DPAPI) on your PC only.
- Songs larger than a few hundred MB are not a problem (user accounts have no 20 MB limit like bots).

## Develop
```bash
cd player && npm install
npm start                       # real app
# UI only, with fake data: open renderer/index.html?mock in any browser
npm run dist                    # Windows installer (run on Windows, or use the GitHub Action)
```

## No API key? Use the web player instead
The bot can serve this same player in your browser (`/player`), see the main README. It needs no Telegram API key, but works only on the songs the bot knows and not above 20 MB.
