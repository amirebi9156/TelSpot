<p align="center"><img src="docs/logo.png" alt="Tel Spot logo" width="150"></p>

<p align="center"><img src="docs/banner.png" alt="Tel Spot" width="100%"></p>

<p align="center">
<b>English</b> · <a href="README.fa.md">فارسی</a><br>
Your music, in Telegram. A light self-hosted bot: Spotify playlists, new releases, lyrics and more, inside a Topics supergroup.<br><br>
<img alt="python" src="https://img.shields.io/badge/python-3.11+-blue"> <img alt="aiogram" src="https://img.shields.io/badge/aiogram-3-2aabee"> <img alt="sqlite" src="https://img.shields.io/badge/state-SQLite-lightgrey"> <img alt="no premium" src="https://img.shields.io/badge/Spotify-no%20login%20needed-1db954">
</p>

## ✨ What it does

| | |
| --- | --- |
| 🎧 **Playlists** | Every public Spotify playlist becomes a topic, with cover, and new tracks are added automatically. Over 100 songs? Import a CSV. |
| 🆕 **New releases** | Follow artists on YouTube and SoundCloud; the first platform to show a new song wins. |
| 📝 **Lyrics + Persian** | Line-by-line Persian translation, lyrics by memory, music-file and voice recognition. |
| 🔎 **Smart search** | Names, links (Spotify, Deezer, YouTube, SoundCloud), lyric lines, inline mode in any chat. |
| ❤️ **Favorites & collections** | React with an emoji and the song is copied to its topic. |
| 👥 **Personal groups** | Anyone can connect their own group. Optional paid plans with Telegram Stars. |
| 🌐 **Persian interface** | Full فارسی UI, per-user settings, download queue with progress and cancel. |

## 📸 Preview

<p align="center">
<img src="docs/menu.png" width="23%"> <img src="docs/search.png" width="23%"> <img src="docs/lyrics.png" width="23%"> <img src="docs/playlists.png" width="23%">
</p>
<p align="center"><sub>Illustrative previews of the bot's screens (menu, search, lyrics with Persian translation, a group with topics).</sub></p>

## 🖥 Desktop player (Windows)
Listen to your group's songs in a Spotify-style player: topics become playlists, with covers, queue, shuffle and media keys. See [`player/`](player/README.md).

## 🚀 Install (one line)

```bash
curl -fsSL -o /tmp/telspot-install.sh https://raw.githubusercontent.com/amirebi9156/TelSpot/main/install.sh && sudo bash /tmp/telspot-install.sh
```

Then manage everything with `sudo telspot` (settings, playlists, artists, logs, `sudo telspot update`).

**You need:** a bot from @BotFather · a **private supergroup with Topics** where the bot is admin (*Manage Topics*, *Pin Messages*) · a server **outside Iran**. Playlists must be **Public**. No Spotify login, developer app or Premium.

> **Renamed from Spotigram?** Run the one-line install once: it moves `/opt/spotigram` to `/opt/telspot` and keeps your settings and data.

## 📚 Details

<details>
<summary><b>Features in depth</b></summary>

Playlists are read from Spotify's public embed page, so each playlist just has to be **Public**.

- **Links:** paste a Spotify / Deezer / YouTube / SoundCloud track (or Spotify artist) link and I open that song like a search result.

- **More results / by lyrics / history:** every search has ➕ More results and 🔤 Search by lyrics buttons; 🕘 Recent searches (`/history`) lists your last searches.

- **Persian interface + personal settings:** `/mysettings` (👤 My settings) sets language (English / فارسی, default from your Telegram language), default lyrics translation and whether searches are remembered.

- **Download queue:** while a song is fetched in private you see your place in the queue, a progress bar and a ✖ Cancel button (up to 3 downloads per person at once).

- **Inline mode:** type `@YourBot song name` in any chat to share songs. In @BotFather run `/setinline` for your bot once. Pick a result and the bot downloads the song and puts the audio **into that very message** (enable `/setinlinefeedback` → Enabled in @BotFather; optional `STORAGE_CHAT_ID` = a private channel the bot uploads to, otherwise it uploads to the person's own bot chat). Songs the bot already has appear instantly; if Telegram refuses, the card keeps a button that opens the bot.

</details>
<details>
<summary><b>Personal groups (multi-user)</b></summary>

Tel Spot is built so that **your server is the origin and everyone personalizes it**:

- **Without a group**: anybody who starts the bot can search songs / artists / lyrics-by-memory and get lyrics in private chat. Songs are sent only to that chat.
- **With their own group**: tap **➕ Connect my own group** (or add the bot to any supergroup with **Topics** on and make it admin with *Manage topics*). The bot checks the group, tells what is missing (with a *Check again* button), then the person gets their own playlists, followed artists, 🆕 New Releases, 🎧 Picks and ❤️ Favorites topics, fully separate from everybody else. The one who added the bot and the group's admins manage it; members can search and get songs.
- **Your (the owner's) group** is shown to everyone as the **⭐ Recommended group**. Regular users cannot add songs, topics or playlists to it; they only search and receive songs privately. Hearts (❤️) in it count for the owner only.
- **Optional or mandatory**: in `/settings` (owner, private chat) switch *joining the main group* between **optional** (default) and **mandatory** (people who have not joined cannot use the bot at all, and cannot connect groups).
- **Limits** for non-owners (`.env`): `USER_MAX_GROUPS` (2), `USER_MAX_PLAYLISTS` (5 per group), `USER_MAX_ARTISTS` (15 per group), `USER_SONGS_PER_HOUR` (20). Set `MAIN_GROUP_LINK` to your invite link (else the bot tries to create one).
- If the bot is removed from a group it is disconnected and its owner is told; the data is kept.
- In BotFather enable **Allow Groups** for the bot (default on). Use `/groups` in private to switch between your groups.

</details>

<details>
<summary><b>Using it from Telegram: commands</b></summary>

Works in a group the bot is connected to and in a private chat with the bot. Send `/menu` for buttons. Management (add/remove playlists, follow artists, 👥 add to group) is for the group's owner and admins; in the owner's main group only the owner manages.

| Command | What it does |
| --- | --- |
| `/menu` | Main menu |
| `/search name` | Search a song or artist (DM: just type the name) |
| `/playlists`, `/addplaylist link` | List / add playlists (DM: paste a Spotify link). Admins only for add/remove |
| `/artists` | Artists you follow for new releases |
| `/users` | Owner only: ids, usernames, block / unblock / revoke |
| `/status` | Health, failed songs, connection check, **Retry failed** (admins) |
| `/favorites` | Link to the Favorites topic and how many songs are in it |
| `/lyrics` | Lyrics (sent to you privately): reply to a song, or `/lyrics Artist - Title`, or in private just send the name / music file |

**Recognise a song from audio**: in private chat send a **voice message**, a video / video note, an audio/MP3 file (also when sent as a file), or a video (10–20 s is best) and the bot tells you which song it is (Shazam's public recognition via `shazamio`, needs `ffmpeg`, installed by the installer). You get the song with the usual buttons (send here / add to group) and a 📝 Lyrics button. Tagged music files still return lyrics. Max 20 MB.

Search takes a song, an artist, or **a line of lyrics you remember** (3+ words; matched through Genius search). Every result has two buttons: tap the **title** to get the song in your private chat with the bot only, or tap **👥** to add it to the `🎧 Picks` topic of the group. Artist pages work the same way. Metadata comes from Deezer's public API. Open an artist for top songs and albums, or open an artist to see top songs and albums (add one song, a page, or a whole album), or tap **Follow** to pick their YouTube / SoundCloud sources; new songs then go to `🆕 New Releases` automatically. Adding playlists in bulk, following and removing are admin-only.

**Alerts**: when something keeps failing (YouTube blocking the server, 5 failed downloads in a row, a Spotify playlist that is no longer Public, a broken artist source) group admins get a message with a suggested fix, and another when it recovers. Admins must press /start in a private chat with the bot to receive them by DM; otherwise they are posted in the group.

**Persian / non-Latin names**: when Deezer has little or nothing, search also lists YouTube results directly (▶️) and offers to follow the typed name.

</details>

<details>
<summary><b>Free vs paid (Telegram Stars)</b></summary>

- **Free for everyone:** search engine, lyrics (+ Persian translation), song recognition. The bot is open to all by default (`/settings` → *Require secret question* brings the old gate back).
- **Paid:** a personal group (own playlists, artists, favorites, collections). The bot shows what the price includes and takes payment in **Telegram Stars** (`PRO_PRICE_STARS`, `PRO_DAYS`; `0` price = free). When time runs out the group pauses (data kept) and resumes after renewal.
- **Your main group** is suggested to everyone; `REQUIRE_JOIN_DEFAULT` / `/settings` decide if joining is mandatory.
- **Owner tools:** `/settings` → *Connected groups* (creator, address, members, plan, disconnect), `telspot`-side `python bot.py groups`, `/payments`, `/grant <id> [days]`, `/revoke <id>`, `/refund <charge id>`. Users get `/buy`, `/paysupport`, `/terms`.

</details>

<details>
<summary><b>Access control and owner</b></summary>

- **Secret question**: set `ACCESS_ANSWER` in the settings (several answers allowed, comma separated; case and spaces are ignored). Anybody using the bot for the first time, in private or in the group, must answer the question (`ACCESS_QUESTION`) in a private chat with the bot. 5 wrong answers lock the user for 15 minutes. Empty `ACCESS_ANSWER` = no question. The answer lives only in your server's `.env`, never in the repo.
- **Users list**: every person who touches the bot is recorded with numeric id, username and name. See them with `sudo telspot users` on the server, or `/users` in the bot (owner only; you can block, unblock or revoke people there).
- **Owner**: put your numeric Telegram id in `OWNER_ID` (get it from @userinfobot), or leave it empty: at start the bot prints a one-time code in the log (`sudo telspot logs`), and sending `/claim CODE` to the bot in private makes you the owner. Only someone who can read the server log can claim. The owner counts as admin everywhere and receives alerts and new-user notices.
- Being verified does not add anyone to the group: membership of the music group is still required.

</details>

<details>
<summary><b>Before you install</b></summary>

1. **Telegram**: create a bot with @BotFather. Create a **private** supergroup, turn **Topics** on, add the bot as admin with **Manage Topics** (and **Pin Messages** for pinned covers). You need the group id (starts with `-100`).
2. **Playlists**: make the playlists you want **Public** in the Spotify app, then copy each link (Share -> Copy link). Add them during install or later from the menu.
3. **Artists** (optional): in the menu choose *Manage artists*, type an artist name, and pick the YouTube channels and SoundCloud profile the bot found (or paste links). An `Artist - Topic` YouTube channel is the auto-generated audio channel and is usually the fastest source.
4. Run the server **outside Iran**.

</details>

<details>
<summary><b>How it works</b></summary>

- **Playlists**: every cycle the bot reads each playlist's embed page and compares it with the database. New tracks are matched on YouTube by name and duration, downloaded as m4a with `yt-dlp` and sent into the playlist's topic. Telegram `file_id`s are reused when a track is in several playlists.
- **New releases**: YouTube channel RSS feeds and SoundCloud profiles are checked every 3 minutes. The first time an artist is added, existing uploads are only recorded, so nothing old is sent. A new upload is ignored if it looks like a teaser/snippet/live/interview, is shorter than 1 or longer than 12 minutes, or is older than 72 hours. Songs are identified by a normalized "artist + title", so `Artist - Song (Official Video)` and `Song` are the same release.
- **Lyrics**: long lyrics are sent as a `.txt` file.
- Everything is stored in `/opt/telspot` (`.env`, `playlists.txt`, `artists.txt`, `state.db`). The two lists are re-read every cycle, so edits need no restart.

</details>

<details>
<summary><b>Playlists over 100 songs (CSV import)</b></summary>

Spotify's public page only exposes ~100 tracks. Export the playlist as CSV (e.g. [exportify.net](https://exportify.net)) and send the `.csv` file to the bot in private chat. It shows how many songs it found and asks to confirm; then it adds them to their own topic in the background. A plain `.txt` with one `Artist - Title` per line works too. Limit per file: `CSV_MAX_TRACKS` (default 500, owner unlimited).

</details>

<details>
<summary><b>Limits</b></summary>

- Only **Public** playlists work, and Spotify's embed page exposes the **first 100 tracks** of a playlist. For longer ones, move already-delivered tracks to another playlist (the bot never deletes anything from Telegram) or split the playlist.
- This relies on unofficial page formats, so Spotify, YouTube or SoundCloud changes can break it. `telspot update` and *Update yt-dlp* fix most cases.
- Release detection is as fast as the platforms' feeds (YouTube RSS can lag a few minutes). Spotify is not monitored.
- Lyrics coverage depends on the community database; some songs (especially non-English) may not be found.

</details>

<details>
<summary><b>Config (.env)</b></summary>

| Key | Meaning |
| --- | --- |
| `BOT_TOKEN` | Telegram bot token |
| `CHAT_ID` | Supergroup id |
| `SYNC_INTERVAL` | Seconds between playlist checks (default 600) |
| `RELEASE_INTERVAL` | Seconds between new-release checks (default 180) |
| `RELEASES_TOPIC_NAME` | Name of the new-releases topic |
| `PICKS_TOPIC_NAME` | Name of the topic for songs added from search |
| `ACCESS_ANSWER`, `ACCESS_QUESTION`, `OWNER_ID` | Secret question for new users, and the owner's id (see Access control) |
| `MAIN_GROUP_LINK`, `USER_MAX_GROUPS`, `USER_MAX_PLAYLISTS`, `USER_MAX_ARTISTS`, `USER_SONGS_PER_HOUR` | Recommended-group link and limits for personal groups |
| `FAV_TOPIC_NAME`, `FAV_EMOJIS` | Favorites topic name; reactions that count as a like (default `❤`, e.g. `❤,🔥`) |
| `RELEASE_MAX_AGE_HOURS`, `RELEASE_MIN_SECONDS`, `RELEASE_MAX_SECONDS` | Release filters |
| `YTDLP_COOKIES` | Optional cookies.txt path if YouTube blocks the server |

</details>


## ⚖️ Notes

For personal use only. Keep the group private, and respect the terms of the services you connect and copyright law in your country.

## Owner: friends and usage
- `/friend <id or @username>` → that person can connect personal groups **for free, forever** (the paywall only applies to everyone else). `/unfriend`, `/friends` to manage.
- `/usage [days]` → searches, downloads, synced songs and added songs per group admin and per user (default 7 days, e.g. `/usage 30`).

## Web music player (`/player`)
A Spotify-style player in the browser (computer or phone) for the songs of **your own groups**: topics become playlists, with covers, queue, shuffle, media keys. No Telegram API key needed.

1. In `/opt/telspot/.env` set `PLAYER_PORT=8088` and `PLAYER_URL=http://YOUR_SERVER_IP:8088` (open that port in the firewall), then `sudo systemctl restart telspot`.
2. In the bot send `/player` and press **Open the player**. The link works once; the browser then stays signed in for 30 days (`/player logout` signs out everywhere).

For HTTPS use a domain and Caddy (`apt install caddy`), `/etc/caddy/Caddyfile`:
```
music.example.com {
    reverse_proxy 127.0.0.1:8088
}
```
then `PLAYER_URL=https://music.example.com` and `PLAYER_HOST=127.0.0.1`.
Notes: songs over 20 MB cannot be served (Telegram bot limit); covers come from Deezer; each person sees only their own groups (the owner also sees the main group).
