# 🌙 Nachtmodus, ⏩ Intro-Skip & ⏱️ OSD-Timeline

> [!NOTE]
> Eine Übersicht aller behobenen Abweichungen zwischen früherer Doku und aktuellem Code findest du in [**`docs/ABWEICHUNGEN_ALT_VS_CODE.md`**](ABWEICHUNGEN_ALT_VS_CODE.md).

---

## 🧭 Funktions-Schnellindex

| Funktion | Auslöser | Kern-Dateien & Funktionen | Verhalten im Überblick |
| :--- | :--- | :--- | :--- |
| **[1. Intro & „Was bisher geschah“ überspringen](#1-intro--was-bisher-geschah-berspringen-theintrodb--manuelles-skip-overlay)** | Automatische Einblendung während eines erkannten Rückblicks (`recap`) oder Intros (`intro`); Bestätigung mit **Mitte / OK** | `xstreamscraper/.../scraper.py` → `get_details()`, `_listitem()`<br>`tmdbhelper/.../monitor/player.py` → `get_playingitem()`, `_fetch_intro_segments()`<br>`service.upnext/.../skip.py` → `Skipper`, `SkipButton`<br>`service.upnext/.../monitor.py` → `run()`, `onNotification()`<br>`skin.arctic.fuse.2/1080i/script-upnext-skip.xml` | Startet beim Episodenstart **sofort vor Artwork/Ratings** die TheIntroDB-v4-Abfrage (`details=true`, Timeout `8s`, Priorität `tmdb_id` → `tvdb_id` → `imdb_id` inkl. `duration_ms`-Matching & Recap-Merge aus Standard-Version). Sendet erkannte **`recap`**- und **`intro`**-Segmente sofort an `service.upnext` (`session_id`, funktioniert auch wenn HLS-Streams anfangs `total_time == 0` melden) und blendet unten rechts einen nativen, automatisch mitwachsenden Button (`Control 3010`, `min="260" max="740"`) mit **`Was bisher geschah überspringen`** bzw. **`Intro skip`** ein. **Kein Auto-Skip** (`autoSkipIntro = false`, `autoSkipRecap = false`). |
| **[2. Nachtmodus / Dialog-Booster (`🌙`)](#2-nachtmodus--dialog-booster-drc-per-1-klick)** | **OSD-Button `🌙`** (Control `6010`) + aktive OSD-Markierung + Episoden-Persistenz | `skin.arctic.fuse.2/shortcuts/toggle_nightmode.py`<br>`skin.arctic.fuse.2/1080i/VideoOSD.xml`, `Includes_OSD.xml`, `Includes_Labels.xml`<br>`tmdbhelper/.../monitor/player.py` → `_apply_nightmode_if_active()` | Sendet 10× `Action(volampup)` (+10 dB in Kodis `SetDynamicRangeCompression` / `CAELimiter`: hebt leise Dialoge um Faktor `3,16×` an, während laute Effekte durch den Limiter bei `1.0` Full-Scale gedeckelt werden), markiert Button `6010` bei aktivem Nachtmodus im OSD mit **`AN`-Badge, `$VAR[ColorHighlight]`-Icon & Kreis-Ring** und schließt das OSD nach 5 Sek. automatisch. |
| **[3. OSD-Header mit echtem Episodentitel](#3-osd-header--echter-episodentitel-label_osd_header)** | **Steuerkreuz Oben (`▲`)**, Pause oder Spulen | `xstreamscraper/.../scraper.py` → `get_episode_title()`, `_listitem()`<br>`skin.arctic.fuse.2/1080i/DialogSeekBar.xml` (Control `3099`)<br>`skin.arctic.fuse.2/1080i/Includes_Labels.xml` → `Label_OSD_Header` | Lädt bei Serien den echten deutschen Episodentitel von TMDb und zeigt `[Serientitel] • [Staffel]x[Folge] • [Episodentitel]` (bzw. bei Pause `Pause • ...` ohne Titel-Dopplung). |
| **[4. Automatisches Ausblenden (5s / 2s Auto-Hide)](#4-automatisches-ausblenden-der-timeline-5s-osd-timer-mit-reset--2s-seekbar)** | Automatisch `5s` nach letzter OSD-Aktion (`VideoOSD.xml`) bzw. `2s` nach Spulen (`DialogSeekBar.xml`) | `skin.arctic.fuse.2/1080i/VideoOSD.xml`<br>`skin.arctic.fuse.2/1080i/Includes_Actions.xml` → `Action_OSD_Button`<br>`skin.arctic.fuse.2/1080i/DialogSeekBar.xml` | Jeder Fokuswechsel (`<onfocus>`) oder Klick (`<onclick>`) auf die OSD-Buttons/Slider setzt den 5-Sekunden-`AlarmClock(osd_timeout)` zurück. Reine Spul-Zeitleiste blendet 2 Sek. nach dem letzten 10s-Sprung aus. |

---

## 1. ⏩ Intro & „Was bisher geschah“ überspringen (TheIntroDB & manuelles Skip-Overlay)

### Kurzüberblick & Bedienung
* Wenn für eine Serienfolge in **TheIntroDB** gültige Zeitstempel für einen **Rückblick (`recap`)** oder ein **Intro (`intro`)** hinterlegt sind, erscheint zu Beginn des jeweiligen Segments unten rechts der vorfokussierte Skip-Button:
  * **Rückblick:** **`Was bisher geschah überspringen`**
  * **Intro:** **`Intro skip`**
  * Der Button passt seine Breite automatisch an die Textlänge an (`min="260" max="740"`, rechtsbündige `<control type="grouplist">` in `script-upnext-skip.xml`).
* **Kein automatisches Überspringen:** Sowohl Rückblick als auch Intro laufen normal weiter, solange du nichts drückst (`autoSkipRecap = false`, `autoSkipIntro = false`).
* **Mitte / OK drücken:** Springt sofort ans Ende des jeweiligen Segments (`player.seekTime(end)`). Folgt direkt nach dem Rückblick ein Intro, erscheint anschließend automatisch der **`Intro skip`**-Button.
* **Zurück-Taste drücken:** Schließt den Button nur für dieses eine Segment (`dismissed = True`), sodass er während desselben Segments nicht erneut aufpoppt – ein nachfolgendes Intro bleibt davon unberührt.
* **Abwarten:** 1 Sekunde vor Ende des Segments (`END_MARGIN = 1.0`) blendet sich der Button von selbst wieder aus.
* **Hinweis zu TheIntroDB-Einträgen `0–0`:** Auf TheIntroDB stehen `recap`-Einträge mit `start_ms: 0, end_ms: 0` für Community-Abstimmungen „Diese Folge hat keinen Rückblick“. Solche Platzhalter (sowie Segmente `< 3s`) werden bewusst ignoriert.

### Technischer Ablauf im Code
1. **Externe IDs (`tvdb_id`, `imdb_id`) direkt aus TMDb ([`scraper.py`](../kodi/addons/script.module.xstreamscraper/resources/lib/scraper.py)):**
   * `get_details()` fragt TMDb mit `append_to_response=alternative_titles,external_ids` ab.
   * `_extract_external_ids()` liest `tvdb_id` und `imdb_id` aus und `_listitem()` schreibt `tvshow.tvdb`, `tvdb`, `tvshow.imdb` und `imdb` direkt auf Kodis `VideoInfoTag`.
2. **Sofort-Start vor Artwork & Ratings (`get_playingitem` & `_fetch_intro_segments` in [`kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py)):**
   * `PlayerMonitor.get_playingitem()` ruft `self.queue_autoplay_episodes()` **unmittelbar nach Auflösung des `VideoInfoTag`** auf – noch **vor** den synchronen Aufrufen `update_artwork()`, `player_item.get_ratings()` und `set_properties()`. So verzögern langsames Artwork-Cropping/Blurring oder Ratings-Anfragen niemals die Abfrage von `0:00`-Rückblicken.
   * `_fetch_intro_segments()` wartet maximal `1.0s` (5 × `0.2s`) auf `getTotalTime()` und baut anschließend priorisierte TheIntroDB-v4-Kandidaten-URLs (Timeout **`8.0s`**, Parameter **`details=true`** für echte `confidence`/`submission_count`-Werte):
     1. **`tmdb_id`** (primär, da TMDbHelpers `season`/`episode`-Koordinaten immer in TMDB-Episodenreihenfolge vorliegen und TheIntroDB v4 TMDB-Koordinaten serverseitig exakt auf den zugehörigen TVDB-Eintrag abbildet; zuerst mit `duration_ms`, danach ohne `duration_ms`).
     2. **`tvdb_id`** (Fallback, falls `tmdb_id` fehlschlägt oder auf eine andere TVDB-ID verweist; redundante Anfragen an dieselbe bereits aufgelöste `tvdb_id` werden übersprungen).
     3. **`imdb_id`** (`tt...`, letzter Fallback).
   * **Recap-Merge über Release-Versionen:** Liefert eine `duration_ms`-Abfrage z. B. nur ein `intro` (weil die gewählte Release-Version keinen eigenen `recap`-Eintrag besitzt), bricht die Schleife nicht mehr vorzeitig ab, sondern prüft zusätzlich die ungefilterte Standard-Version (ohne `duration_ms`) und führt fehlende `recap`- bzw. `intro`-Segmente zusammen (`segments_by_kind`).
   * `_parse_introdb_response()` validiert jedes Segment in `recap` und `intro`:
     * `end_ms` muss vorhanden sein; `start_ms: null` wird auf `0` normiert.
     * **Gültigkeitsregeln:** `start_sec >= 0.0`, `end_sec > start_sec`, Mindestlänge **`(end_sec - start_sec) >= 3.0` Sekunden**, und (sofern `total_time > 0`) **`end_sec < (total_time - 2.0)`**.
     * **Deduplizierung:** Überlappende Kandidaten desselben Typs werden nach `confidence + submission_count * 0.001` sortiert und dedupliziert.
   * **Sofort-Versand für `0:00`-Rückblicke:** Sobald `skip_segments` vorliegen und `_queue_episodes_worker()` die Playlist noch lädt, wird ein erstes `Other.upnext_data`-Signal mit eindeutiger `session_id` sofort an `service.upnext` gesendet. Nach Abschluss von `playlist_ready.wait(timeout=6.0)` folgt das angereicherte Signal (`next_episode`, `play_url`) mit **derselben `session_id`**.
3. **Überwachung, HLS-Sofortauswertung, Session-Erhalt & Einblendung in `service.upnext` ([`skip.py`](../kodi/addons/service.upnext/resources/lib/skip.py), [`monitor.py`](../kodi/addons/service.upnext/resources/lib/monitor.py), [`script.py`](../kodi/addons/service.upnext/resources/lib/script.py), [`strings.po`](../kodi/addons/service.upnext/resources/language/resource.language.de_de/strings.po)):**
   * `UpNextMonitor.run()` wertet `self.skipper.update(self.api.data, play_time)` bereits aus, **auch wenn ein HLS/Adaptive-Stream anfangs (oder dauerhaft) `total_time <= 0` meldet** – da `skip_segments` explizite Sekunden-Grenzen besitzen, gehen `0:00`-Rückblicke nicht während des Wartens auf die Gesamtlaufzeit verloren.
   * `UpNextMonitor.onNotification()` setzt `self.skipper.reset()` nur zurück, wenn sich die `session_id` ändert – das zweite, angereicherte Signal der laufenden Folge schließt oder resettet einen bereits offenen/übersprungenen Recap-Button nicht.
   * `active_segment(segments, play_time, self.handled)` klemmt eventuellen Start-Jitter auf `max(0.0, play_time)`, ignoriert bereits übersprungene oder geschlossene Segmente und prüft `start <= pos < (end - 1.0)` (`END_MARGIN = 1.0`).
   * `Skipper.update()` nutzt `localize(30052/30053)` mit deutschem `FALLBACK_LABELS`-Schutz (`Intro skip` / `Was bisher geschah überspringen`), und `SkipButton.onInit()` setzt sowohl `Window.Property(label)` als auch direkt `getControl(3010).setLabel(self.label)`.
   * [`kodi/addons/skin.arctic.fuse.2/1080i/script-upnext-skip.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/script-upnext-skip.xml) nutzt eine native rechtsbündige `<control type="grouplist">` mit einem einzelnen Auto-Width-`<control type="button" id="3010">` (`<width min="260" max="740">auto</width>`).
   * **GUI-Selbsttest auf dem TV:** Über *Add-ons → Up Next → Einstellungen → Entwickler → Überspringen-Button testen* (`test_skip_button()` in [`script.py`](../kodi/addons/service.upnext/resources/lib/script.py)) werden nacheinander **`Intro skip`** (4 Sek.) und **`Was bisher geschah überspringen`** (6 Sek.) zur optischen Kontrolle eingeblendet.
4. **Aktion bei Tastendruck (`SkipButton` & `Skipper.skip`):**
   * Bei Klick auf Control **`3010`** prüft `Skipper.skip(segment)` `now < segment[2] - 1.0`, schließt den Button (`self.hide()`) und führt `self.player.seekTime(segment[2])` aus.
   * Das Segment wird in `self.handled` gespeichert, sodass der Button für dieses Segment nicht erneut erscheint.

---

## 2. 🌙 Nachtmodus / Dialog-Booster (DRC per 1-Klick & aktive OSD-Markierung)

### Kurzüberblick & Bedienung
* **Ein-/Ausschalten:** Während der Wiedergabe **Steuerkreuz Oben (`▲`)** drücken → unten rechts auf das **`🌙`-Symbol (Button `6010`)** klicken.
  * **Ein:** *„🌙 Nachtmodus: Aktiviert (+10 dB Dialog-Boost & DRC)“* – hebt leise Stimmen um **+10 dB** an und begrenzt laute Effekte über Kodis Audio-Limiter.
  * **Visuelle Markierung wenn „An“:** Solange der Nachtmodus aktiv ist (`Window(Home).Property(NightMode_Active) == true`), ist Button `6010` im OSD dauerhaft hervorgehoben: Das Mond-Icon leuchtet in der Skin-Akzentfarbe (`$VAR[ColorHighlight]`), darunter steht das Badge **`AN`** (`$VAR[Label_OSD_NightMode_Badge]`), und auch wenn der Fokus auf einem anderen Button liegt, bleibt der Button durch einen halbtransparenten Kreis (`common/circle.png`, `colordiffuse="33ffffff"`) als aktiv markiert.
  * **Aus:** *„☀️ Normalmodus: Deaktiviert (0 dB Standard)“* – senkt die Verstärkung wieder um `-10 dB` auf `0 dB` ab und entfernt die `AN`-Markierung.
  * **Automatisches OSD-Ausblenden:** Nach dem Klick auf `🌙` startet der 5-Sekunden-Countdown neu, sodass sich die OSD-Leiste nach 5 Sekunden ohne weiteren Tastendruck von selbst schließt.

### Warum werden laute Soundeffekte bei `+10 dB` NICHT mitverstärkt?
`Action(volampup)` in Kodi ist **keine normale Lautstärke-Erhöhung**, sondern steuert Kodis **Dynamikkompression (DRC) mit Peak-Limiter** (`SetDynamicRangeCompression` → `CAELimiter` in ActiveAE):
* `+10 dB` entspricht einem Verstärkungsfaktor von `m_amplify = 10^(10/20) ≈ 3,16`.
* **Leise Passagen (z. B. Dialoge mit Pegel `0,15`):** `0,15 × 3,16 = 0,47 <= 1,0` → die Stimme wird voll um `+10 dB` angehoben.
* **Laute Effekte (z. B. Explosionen nahe `0,95`):** `0,95 × 3,16 = 3,00 > 1,0` → Kodis `CAELimiter` greift sofort ein, setzt `m_attenuation = 1.0 / sample` und deckelt den Ausgang exakt bei **`1.0` (0 dBFS)** (Hold `25 ms`, Release `100 ms`).
* **Ergebnis:** Der Lautstärke-Abstand zwischen leisen Stimmen und lauten Effekten schrumpft um bis zu 10 dB. Wenn man anschließend die TV-Lautstärke etwas herunterdreht, bleiben Dialoge klar verständlich, während Explosionen deutlich leiser sind.
* **Wichtiger Hinweis zu Passthrough:** Bei aktivem Audio-Passthrough (z. B. Dolby Digital / DTS Bitstream an einen AVR) deaktiviert Kodi `volampup` automatisch, da der Decoder im AVR sitzt und ActiveAE nicht in den PCM-Stream eingreift.

### Technischer Ablauf im Code
1. **Toggle-Skript ([`kodi/addons/skin.arctic.fuse.2/shortcuts/toggle_nightmode.py`](../kodi/addons/skin.arctic.fuse.2/shortcuts/toggle_nightmode.py)):**
   * Prüft im Home-Window (`xbmcgui.Window(10000)`), ob `win.getProperty("NightMode_Active") == "true"` gesetzt ist.
   * Sendet in einer Schleife **10-mal** `xbmc.executebuiltin("Action(volampup)")` (`+10.0 dB` DRC-Verstärkung) bzw. beim Ausschalten **10-mal** `Action(volampdown)` (`-10.0 dB`) und aktualisiert `NightMode_Active`.
2. **Aktive Hervorhebung im Skin ([`VideoOSD.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/VideoOSD.xml), [`Includes_OSD.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/Includes_OSD.xml), [`Includes_Labels.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/Includes_Labels.xml)):**
   * Button `6010` in `VideoOSD.xml` (Zeilen 203–218) setzt `<label>$VAR[Label_OSD_NightMode_Badge]</label>` (`AN` bei aktivem Nachtmodus) und `<textcolor>$VAR[ColorHighlight]</textcolor>` und übergibt `active_condition` sowie `iconoffset_condition` (`String.IsEqual(Window(Home).Property(NightMode_Active),true)`) an `OSD_Button_Icon_Overlay`.
   * `OSD_Button_Icon_Overlay` in `Includes_OSD.xml` (Zeilen 462–518) zeichnet bei `[$PARAM[active_condition]] + !Control.HasFocus($PARAM[id])` einen Kreis-Hintergrund (`colordiffuse="33ffffff"`) und färbt das Icon in `$VAR[ColorHighlight]` statt `panel_fg_70`.
3. **Automatische Persistenz über Episoden- und Staffelwechsel (`_apply_nightmode_if_active` in [`player.py`](../kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/monitor/player.py), Zeilen 476–484):**
   * Da Kodi `volamp` beim Laden eines neuen Videostreams auf `0 dB` zurücksetzt, prüft `PlayerMonitor.get_playingitem()` bei jedem neuen Videostart `if Window(10000).getProperty("NightMode_Active") == "true":` und führt automatisch erneut **10-mal `Action(volampup)`** aus.

---

## 3. 📺 OSD-Header & Echter Episodentitel (`Label_OSD_Header`)

### Kurzüberblick & Bedienung
Über der Zeitleiste (`Control 3099` in [`DialogSeekBar.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/DialogSeekBar.xml)) wird der vollständige Medientitel eingeblendet:
* **Serien:** `[Serientitel] • [Staffel]x[Folge] • [Episodentitel]` (z. B. `My Name Is Earl • 1x01 • Pilot`)
* **Filme:** `[Filmtitel]`
* **Live-TV:** `Kanal [Nr] • [Sendung]` bzw. `[Sendername] • [Sendung]`
* **Bei Pause:** `Pause • [Serientitel] • [Staffel]x[Folge] • [Episodentitel]` (bzw. `Pause • [Filmtitel]`)

### Technischer Ablauf im Code
1. **Abruf des echten deutschen Episodentitels (`get_episode_title` in [`scraper.py`](../kodi/addons/script.module.xstreamscraper/resources/lib/scraper.py), Zeilen 323–335):**
   * Beim Start einer Episode (sowohl über `_search_and_play` als auch über `select_and_play`) ruft der Scraper `https://api.themoviedb.org/3/tv/{id}/season/{season}/episode/{episode}?api_key=...&language=de` (14 Tage im `cRequestHandler`-Cache) ab und liest `ep_data.get("name")` in `media_meta['episode_title']`.
   * In [`_listitem()`](../kodi/addons/script.module.xstreamscraper/resources/lib/scraper.py) (Zeilen 823–860) wird `info_tag.setTvShowTitle(meta['title'])` auf den Seriennamen und `info_tag.setTitle(ep_title)` auf den Episodentitel gesetzt.
2. **Formatierung in `Label_OSD_Header` ([`Includes_Labels.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/Includes_Labels.xml), Zeilen 928–958):**
   * Während Spulen (`Player.Seeking | Player.HasPerformedSeek(3)`): Zeigt `Suche +00:10` / `-00:10`.
   * Während Pause (`Player.Paused`, Zeilen 948–950) und Wiedergabe (Zeilen 953–954): Prüft jeweils `!String.IsEqual(VideoPlayer.TVShowTitle,VideoPlayer.Title)`. Sind Serienname und Episodentitel unterschiedlich, werden beide getrennt durch `•` angezeigt; falls für eine Folge kein eigener Episodentitel existiert (`TVShowTitle == Title`), wird nur `[Serientitel] • [Staffel]x[Folge]` ohne Dopplung ausgegeben.

---

## 4. ⏱️ Automatisches Ausblenden der Timeline (5s OSD-Timer mit Reset & 2s Seekbar)

### Kurzüberblick & Bedienung
* **Vollständiges Video-OSD (geöffnet mit Steuerkreuz Oben `▲`):** Blendet sich nach **5 Sekunden ohne Tastendruck** automatisch aus. Jede Navigation zwischen den OSD-Buttons oder dem Timeline-Slider sowie ein Klick auf `🌙 Nachtmodus` setzt den 5-Sekunden-Timer zurück.
* **Reine Spul-Zeitleiste (bei Steuerkreuz Links / Rechts `◄` / `►`):** Blendet sich bereits **2 Sekunden** nach dem letzten 10-Sekunden-Sprung automatisch aus.

### Technischer Ablauf im Code
1. **Start & Reset des 5-Sekunden-Timers ([`VideoOSD.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/VideoOSD.xml) & [`Includes_Actions.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/Includes_Actions.xml), Zeilen 740–747):**
   * Beim Öffnen von `VideoOSD.xml` (Zeile 9) startet `<onload>` den Timer `AlarmClock(osd_timeout, ..., 00:05, silent)`.
   * Jeder Button `6001`–`6010` (über `Defs_OSD_Button`) sowie der Timeline-Slider `8200` bindet `Action_OSD_Button` ein:
     ```xml
     <include name="Action_OSD_Button">
         <onfocus condition="!String.IsEmpty(Skin.String(OSD_Timeout)) + [Window.IsVisible(videoosd) | Window.IsVisible(musicosd)]">AlarmClock(osd_timeout,RunScript(script.skinvariables,run_executebuiltin=special://skin/shortcuts/builtins/skinvariables-closeosd.json,use_rules=True),$INFO[Skin.String(OSD_Timeout),00:,],silent)</onfocus>
         <onfocus condition="String.IsEmpty(Skin.String(OSD_Timeout)) + [Window.IsVisible(videoosd) | Window.IsVisible(musicosd)]">AlarmClock(osd_timeout,RunScript(script.skinvariables,run_executebuiltin=special://skin/shortcuts/builtins/skinvariables-closeosd.json,use_rules=True),00:05,silent)</onfocus>
         <onunfocus>CancelAlarm(osd_timeout,true)</onunfocus>
         <onclick condition="!String.IsEmpty(Skin.String(OSD_Timeout)) + [Window.IsVisible(videoosd) | Window.IsVisible(musicosd)]">AlarmClock(osd_timeout,RunScript(script.skinvariables,run_executebuiltin=special://skin/shortcuts/builtins/skinvariables-closeosd.json,use_rules=True),$INFO[Skin.String(OSD_Timeout),00:,],silent)</onclick>
         <onclick condition="String.IsEmpty(Skin.String(OSD_Timeout)) + [Window.IsVisible(videoosd) | Window.IsVisible(musicosd)]">AlarmClock(osd_timeout,RunScript(script.skinvariables,run_executebuiltin=special://skin/shortcuts/builtins/skinvariables-closeosd.json,use_rules=True),00:05,silent)</onclick>
     </include>
     ```
   * Da in [`kodi/userdata/addon_data/skin.arctic.fuse.2/settings.xml`](../kodi/userdata/addon_data/skin.arctic.fuse.2/settings.xml) `<setting id="osd_timeout" type="string">05</setting>` gesetzt ist (und zusätzlich der `00:05`-Fallback existiert), startet jeder Fokuswechsel und jeder Klick auf Play/Pause (`6001`) oder Nachtmodus (`6010`) den 5-Sekunden-Countdown neu.
   * Nur beim Öffnen von Einstellungs-Dialogen (`6005` Info, `6006` Audio, `6007` Untertitel, `6008` Video, `6009` Stream-Wechsel) oder der Episoden-Schublade (`Window 1140`) wird `CancelAlarm(osd_timeout,true)` gerufen, damit sich der Dialog nicht während der Auswahl schließt.
2. **2-Sekunden-Ausblendung beim Spulen ([`DialogSeekBar.xml`](../kodi/addons/skin.arctic.fuse.2/1080i/DialogSeekBar.xml), Zeile 6):**
   Über die Sichtbarkeitsbedingung `Player.Seeking | Player.HasPerformedSeek(2)` wird die untere Zeitleiste beim direkten 10-Sekunden-Spulen (`◄` / `►`) ohne Button-Leiste eingeblendet und exakt 2 Sekunden nach dem letzten Sprung ausgeblendet.
