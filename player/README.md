# Tel Spot Player

A desktop music player for the songs in your Telegram music group (the one the Tel Spot bot fills). It signs in with **your own Telegram account**, shows your groups and their **topics as playlists**, with covers, queue, shuffle/repeat, media keys and an offline cache.

<p align="center"><img src="../docs/player.png" width="85%"><br><sub>Preview with sample data.</sub></p>

## Install (Windows)
1. Open the repo's **Releases** page and download from **Tel Spot Player (Windows)**: `TelSpotPlayer-Setup-….exe` (installer) or `TelSpotPlayer-Portable-….exe` (no install). Windows SmartScreen may warn about an unsigned app: *More info → Run anyway*.
2. **Connect to your bot (recommended, no Telegram API key):** switch the web player on in the bot (see the main README: `PLAYER_PORT`, `PLAYER_URL`), send `/player` to the bot, right-click **Open the player → Copy link address**, paste it in the app. The app remembers the server (`Ctrl+Shift+S` changes it).
3. *Advanced:* sign in with your own Telegram account instead (needs an API ID/hash from <https://my.telegram.org>, a proxy field is available if Telegram is blocked).

## Use
- Pick a group (🗂 = group with topics). Each topic is a playlist. Click a song to play; the queue is that topic.
- `Space` play/pause · `←/→` seek 5 s · `Ctrl+←/→` previous/next · keyboard media keys work.
- Songs are cached (up to ~2 GB) so replays are instant; *Settings* has *Clear cache* and *Sign out*.

## Notes
- Server mode shows what the bot knows (songs up to 20 MB). Account mode reads the group directly and has no size limit. Both only **read**; nothing is sent or deleted.
- Your API keys and login session are stored encrypted by Windows (DPAPI) on your PC only.
- Songs larger than a few hundred MB are not a problem (user accounts have no 20 MB limit like bots).

## Develop
```bash
cd player && npm install
npm start                       # real app
# UI only, with fake data: open renderer/index.html?mock in any browser
npm run dist                    # Windows installer (run on Windows, or use the GitHub Action)
```

