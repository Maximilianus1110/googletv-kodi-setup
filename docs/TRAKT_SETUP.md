# 🎬 Trakt-Integration, Scrobbling & „Weiterschauen“-Mechanik

> [!NOTE]
> Abweichungen zur früheren Kurz-Dokumentation (z. B. die tatsächliche Gesehen-Schwelle von **80 %** statt 85 % im Code) sind in [**`docs/ABWEICHUNGEN_ALT_VS_CODE.md`**](ABWEICHUNGEN_ALT_VS_CODE.md) aufgeführt.

---

## 🧭 Funktions-Schnellindex

| Funktion | Beteiligte Dateien & Klassen | Verhalten im Überblick |
| :--- | :--- | :--- |
| **[1. Trakt-Autorisierung & Token-Sicherung](#1-trakt-konto-verbinden--automatische-token-bernahme-bei-updates)** | `plugin.video.themoviedb.helper/settings.xml`<br>`script.module.tmdbhelper.sync.trakt/settings.xml`<br>[`backup_manager.py`](../kodi/addons/script.googletv.updater/resources/lib/backup_manager.py), [`ui.py`](../kodi/addons/script.googletv.updater/resources/lib/ui.py)<br>[`install.sh`](../install.sh) | Einmalige OAuth-Kopplung über `trakt.tv/activate`. Sowohl der On-TV Updater (`script.googletv.updater`) als auch `install.sh` sichern, validieren und synchronisieren die Trakt-OAuth-Sitzung und aktivieren `script.module.tmdbhelper.sync.trakt`. |
| **[2. TMDb-Metadaten-Injektion & `PlayerInfoString`](#2-metadaten-injektion-beim-abspielen-_listitem-in-scraperpy)** | [`xstreamscraper/.../scraper.py`](../kodi/addons/script.module.xstreamscraper/resources/lib/scraper.py) → `get_details()`, `_listitem()`, `_update_tmdbhelper_playerstring()`<br>[`tmdbhelper/.../action/resolver.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/player/action/resolver.py) → `execute_seturl()`, `execute_player()` | Der Scraper lädt inkl. `external_ids` (`tmdb`, `tvdb`, `imdb`), schreibt alle IDs ins `VideoInfoTag` und aktualisiert `TMDbHelper.PlayerInfoString` vor jedem Start (auch bei UpNext-Autoplay & Stream-Wechsel). |
| **[3. Live-Scrobbling, HLS-Recovery & 80-%-Schwelle](#3-live-scrobbling-zeitmessung--die-80--gesehen-schwelle)** | [`tmdbhelper/.../monitor/player.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py) → `PlayerMonitor`<br>[`tmdbhelper/.../monitor/scrobbler.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/scrobbler.py) → `PlayerScrobbler`<br>[`tmdbhelper_sync_trakt/scrobbler.py`](../kodi/addons/script.module.tmdbhelper.sync.trakt/resources/lib/tmdbhelper_sync_trakt/scrobbler.py) | Übernimmt Live-Metadaten als Fallback/Override bei veraltetem `PlayerInfoString`, aktualisiert `total_time` dynamisch nach HLS-Start (`0s` → echte Länge) und synct ab **80 %** als „Gesehen“. |
| **[4. Personalisierte Trakt-Widgets auf der Startseite](#4-die-trakt-widgets-auf-der-startseite--in-den-men-hubs)** | [`skinvariables-shortcut-homemenu.json`](../kodi/userdata/addon_data/script.skinvariables/nodes/skin.arctic.fuse.2/skinvariables-shortcut-homemenu.json)<br>[`skinvariables-shortcut-sidemenu.json`](../kodi/userdata/addon_data/script.skinvariables/nodes/skin.arctic.fuse.2/skinvariables-shortcut-sidemenu.json) | 5 Trakt-gestützte Reihen auf der Startseite (`sync_inprogress`, `sync_nextepisodes`, `sync_watchlist`, `trakt_becauseyouwatched` für Filme & Serien). |

---

## 1. 🔑 Trakt-Konto verbinden & Automatische Token-Übernahme bei Updates

### Einmalige Einrichtung in Kodi
1. Falls noch nicht vorhanden, erstelle ein kostenloses Konto auf **[trakt.tv](https://trakt.tv)**.
2. Öffne in Kodi die Einstellungen von **TMDbHelper Sync - Trakt** (*Add-ons* → *Abhängigkeiten / Meine Add-ons* → *TMDbHelper Sync - Trakt* → *Konto autorisieren*, alternativ über *TMDb Helper → Einstellungen → Sync-Provider → Trakt*).
3. Gib den angezeigten Code auf **[trakt.tv/activate](https://trakt.tv/activate)** ein und bestätige.

### Wie On-TV Updater (`script.googletv.updater`) & [`install.sh`](../install.sh) deine Trakt-Sitzung schützen
Die OAuth-Zugangsdaten werden unter `userdata/addon_data/` gespeichert:
1. `script.module.tmdbhelper.sync.trakt/settings.xml` (aktueller OAuth-JSON-Token `<setting id="token">...</setting>` seit TMDb Helper v6.21+)
2. `plugin.video.themoviedb.helper/settings.xml` (Sync-Provider-Auswahl `sync_provider_watched`, `sync_provider_watchlist`, `sync_provider_collection`, `sync_provider_scrobbling = trakt` sowie optionales Legacy-`<setting id="trakt_token">`)

* **On-TV Updater ([`backup_manager.py`](../kodi/addons/script.googletv.updater/resources/lib/backup_manager.py), [`ui.py`](../kodi/addons/script.googletv.updater/resources/lib/ui.py)):**
  * Liest vor dem Update sowohl die Disk-Datei als auch einen ggf. frisch in Kodis Arbeitsspeicher aktualisierten Token (`Window(10000)` `TMDbHelper.TraktUserToken` / Live-Addon-Setting) aus und übernimmt automatisch den neuesten gültigen OAuth-JSON-Token.
  * Validiert die XML-Struktur und repariert beschädigte `settings.xml`-Dateien automatisch; erzwingt bei vorhandenem Login `sync_provider_* = trakt` in `plugin.video.themoviedb.helper/settings.xml`.
  * Wartet nach `UpdateLocalAddons()` kurz (`1500 ms`), aktiviert `script.module.tmdbhelper.sync.trakt` und `script.module.tmdbhelper.sync.kodi` per JSON-RPC (`Addons.SetAddonEnabled`), leert veraltete Trakt-Auth-Cooldowns (`TMDbHelper.TraktRefreshTimeStamp`, `TraktIsAuth`) und synchronisiert den wiederhergestellten Token in Kodis laufende Add-on-Instanz, damit Kodi ihn beim Beenden nicht überschreibt.
  * Falls auf dem Gerät kein gültiger Trakt-Token vorhanden war (z. B. nach einem älteren Update vor dem Regex-Fix `545b9a9`), zeigt der Abschlussdialog einen deutlichen Hinweis zum einmaligen Neu-Einloggen.
* **PC-Installer ([`install.sh`](../install.sh)):** Sichert beide `settings.xml`-Dateien per ADB vor dem Entpacken, spielt sie wieder ein und aktiviert `script.module.tmdbhelper.sync.trakt` sowie `script.module.tmdbhelper.sync.kodi` direkt in `Addons33.db`.

---

## 2. 🏷️ Metadaten-Injektion beim Abspielen (`_listitem` in `scraper.py`)

Da Streams von Hostern wie VOE, Filemoon oder VAVOO reine `.m3u8`- oder `.mp4`-URLs ohne eigene Metadaten sind, wüsste Kodi normalerweise nicht, welcher Film oder welche Serienfolge gerade läuft.

### Technischer Ablauf im Code
1. **Abruf der offiziellen TMDb-Metadaten inkl. `external_ids` ([`scraper.py`](../kodi/addons/script.module.xstreamscraper/resources/lib/scraper.py)):**
   `get_details(_type, _id)` ruft `https://api.themoviedb.org/3/{tv|movie}/{id}?api_key=...&language=de&region=DE&append_to_response=alternative_titles,external_ids` (14 Tage lokal gecacht) ab. `_extract_external_ids(data)` liest daraus `imdb` und `tvdb` aus und füllt `media_meta` (`type`, `tmdb_id`, `season`, `episode`, `title`, `episode_title`, `year`, `imdb`, `tvdb`).
2. **Befüllen des `VideoInfoTag` & `TMDbHelper.PlayerInfoString` (`_listitem`, `_update_tmdbhelper_playerstring`, `_play`, `_replay`):**
   * Vor dem Start setzt `_update_tmdbhelper_playerstring(meta)` die Home-Property `TMDbHelper.PlayerInfoString` exakt auf den laufenden Film bzw. die laufende Episode (`tmdb_type`, `tmdb_id`, `season`, `episode`, `imdb_id`, `tvdb_id`). Dadurch werden auch **UpNext-Autoplay-Folgen** und **Stream-Wechsel** (`change_stream.py`) korrekt gescrobbelt.
   * Ebenso ruft [`resolver.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/player/action/resolver.py) `self.update_playerstring()` jetzt **vor** `setResolvedUrl()` bzw. `Player().play()` auf, um Startup-Race-Conditions zu vermeiden.
   * `_listitem()` setzt `MediaType`, `tmdb`/`tvshow.tmdb`, `imdb`/`tvshow.imdb`, `tvdb`/`tvshow.tvdb`, `Season`, `Episode` und `TVShowTitle` direkt auf Kodis `VideoInfoTag`.
3. **Auslesen durch TMDb Helper (`PlayerItem.meta` in [`player.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py)):**
   Sobald das Video startet (`onAVStarted`), liest `PlayerItem` diese `UniqueID`-Tags aus `getVideoInfoTag()` aus, übergibt sie als `item_meta` an `PlayerScrobblerFactory` und setzt die Home-Window-Properties `TMDbHelper.Player.playing.*`.

---

## 3. ⏱️ Live-Scrobbling, HLS-Recovery & die 80-%-Gesehen-Schwelle

### Technischer Ablauf im Code ([`player.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py), [`scrobbler.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/scrobbler.py), [`scrobblers.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/scrobblers.py))

1. **Robuste Identität & Start nach Resume-Seek (`get_playingitem` & `PlayerScrobbler._init_item_identity`):**
   * `self.scrobbler = PlayerScrobblerFactory(total_time=self.getTotalTime(), item_meta=self.get_scrobbler_item_meta())` erzeugt für jeden aktivierten Sync-Provider (z. B. `trakt`) eine `PlayerProviderScrobbler`-Instanz.
   * Ist `TMDbHelper.PlayerInfoString` leer oder veraltet (z. B. noch auf Episode 1 während Episode 2 über UpNext läuft), überschreibt `_init_item_identity()` automatisch mit den Live-Metadaten (`item_meta`) des tatsächlich laufenden Videos.
   * `ProviderScrobbler.get_scrobbler_item()` ([`script.module.tmdbhelper.sync.trakt/.../scrobbler.py`](../kodi/addons/script.module.tmdbhelper.sync.trakt/resources/lib/tmdbhelper_sync_trakt/scrobbler.py)) normiert numerische `tmdb_id`-Werte gemäß Trakt-v2-API als `int`.
   * `self.wait_for_seek(10)` wartet nach Videostart `10` Sekunden (und solange `Player.Seeking` aktiv ist), bevor `self.scrobbler_start()` `scrobble('start')` an Trakt sendet.
2. **HLS-Duration-Recovery (`update_total_time`):**
   * Meldet ein `.m3u8`/HLS-Stream (`inputstream.adaptive`) bei `onAVStarted()` zunächst `getTotalTime() == 0`, aktualisieren `scrobbler_update()` und `scrobbler_sync()` den Wert über `update_total_time()`, sobald die echte Laufzeit vorliegt, und holen `scrobbler_start()` automatisch nach (statt das Scrobbling dauerhaft stummzuschalten).
3. **Interne Stoppuhr & Synchronisationspunkte (`PlayerScrobbler`):**
   * `PlayerScrobbler` führt über `self.start_time = set_timestamp(-value)` eine eigene fortlaufende Zeitmessung (Fortschritt geklemmt auf `0..100 %`) und gleicht diese bei `onPlayBackPaused`, `onPlayBackResumed`, `onPlayBackSeek`, im Vollbild-Poller (`on_fullscreen` → `scrobbler_sync`) sowie bei `onPlayBackStopped`/`onPlayBackEnded` mit `self.getTime()` ab.
   * **Schutz bei vorzeitigem Episodenwechsel (Abspann-Autoplay):** Wechselt Kodi nach dem 15-Sekunden-Abspann-Countdown direkt auf Folge `N+1`, erkennt `PlayerMonitor.scrobbler_update()` (`if self.previous_item and self.current_item and self.current_item != self.previous_item: return`), dass der Player bereits die neue Datei geladen hat, und überschreibt den Fortschritt der beendeten Folge **nicht** mit `0.0s` der neuen Folge.
4. **Ab wann gilt ein Film / eine Folge als „Gesehen“ vs. „Angefangenes Video“?**
   * **Unter 80 % Fortschritt (`progress < 80`):**
     Wird das Video pausiert oder gestoppt, sendet Trakt den exakten prozentualen Fortschritt. Der Titel erscheint mit Fortschrittsbalken in der Reihe **„▶️ Weiterschauen“ (`sync_inprogress`)** und kann beim nächsten Klick nahtlos fortgesetzt werden.
   * **Ab exakt 80 % Fortschritt (`progress >= 80` / `getTime() / getTotalTime() >= 0.8`):**
     * Bereits während das Video noch im Vollbild läuft, prüft `PlayerMonitor.scrobbler_sync()` regelmäßig `(self.getTime() / total_time) < 0.8`.
     * Sobald **80 %** erreicht sind (oder das Video bei `>= 80 %` gestoppt wird), ruft `PlayerScrobbler.sync()` / `stop()` `self.scrobble('stop')` auf und triggert `self.playback_refresh.refresh(sync=self.progress >= 80)`.
     * Dadurch wird die Episode bei Trakt sofort als **Gesehen** verbucht, die lokalen Widget-Caches werden invalidiert und in **„📺 Nächste Episoden“ (`sync_nextepisodes`)** rückt automatisch Folge `N+1` nach.
5. **Zusätzlicher Schutz durch `service.upnext` (`markWatchedEarly = true`):**
   * Beim Übergang über das UpNext-Popup sendet [`playbackmanager.py`](../kodi/addons/service.upnext/resources/lib/playbackmanager.py) zusätzlich das interne Signal `NEXTUPWATCHEDSIGNAL`.
   * Für lokale Kodi-Bibliothekseinträge (die standardmäßig erst ab 90 % `playcountminimumpercent` als gesehen zählen) prüft `check_previous_watched()` **10 Sekunden (`WATCHED_CHECK_DELAY = 10`)** nach dem Start der neuen Folge, ob Kodi den `playcount` erhöht hat, und setzt ihn andernfalls per JSON-RPC (`VideoLibrary.SetEpisodeDetails`) nach.

---

## 4. 📺 Die Trakt-Widgets auf der Startseite & in den Menü-Hubs

In [`skinvariables-shortcut-homemenu.json`](../kodi/userdata/addon_data/script.skinvariables/nodes/skin.arctic.fuse.2/skinvariables-shortcut-homemenu.json) und [`skinvariables-shortcut-sidemenu.json`](../kodi/userdata/addon_data/script.skinvariables/nodes/skin.arctic.fuse.2/skinvariables-shortcut-sidemenu.json) sind folgende Trakt-Pfade vorkonfiguriert:

| Widget-Titel | Bereich | Interner Plugin-Pfad | Darstellung | Funktion |
| :--- | :--- | :--- | :--- | :--- |
| **▶️ Weiterschauen** | `Entdecken` (Startseite) | `plugin://plugin.video.themoviedb.helper/?info=sync_inprogress&widget=true` | `Landscape` | Angefangene Filme & Serienfolgen (`< 80 %`) mit Fortschrittsbalken und Resume-Punkt. |
| **📺 Nächste Episoden** | `Entdecken` (Startseite) | `plugin://plugin.video.themoviedb.helper/?info=sync_nextepisodes&tmdb_type=tv&widget=true` | `Landscape` | Die jeweils nächste ungesehene Episode (`N+1`) aller von dir begonnenen Serien. |
| **📌 Meine Trakt Watchlist** | `Entdecken`, `Filme`, `Serien` | `plugin://plugin.video.themoviedb.helper/?info=sync_watchlist&tmdb_type={both\|movie\|tv}&widget=true` | `Poster` | Deine persönliche Merkliste aus Trakt (auf der Startseite kombiniert `both`, in den Hubs getrennt nach `movie` bzw. `tv`). |
| **💡 Filme für dich (Weil du geschaut hast)** | `Entdecken`, `Filme` | `plugin://plugin.video.themoviedb.helper/?info=trakt_becauseyouwatched&tmdb_type=movie&widget=true` | `Poster` | Dynamische Empfehlungen basierend auf deinen zuletzt auf Trakt gesehenen Filmen. |
| **🎯 Serien für dich (Weil du geschaut hast)** | `Entdecken`, `Serien` | `plugin://plugin.video.themoviedb.helper/?info=trakt_becauseyouwatched&tmdb_type=tv&widget=true` | `Poster` | Dynamische Empfehlungen basierend auf deinen zuletzt auf Trakt gesehenen Serien. |
