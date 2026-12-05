# -*- coding: utf-8 -*-
import json, os, socket, sys, time, xbmc, xbmcplugin, xbmcgui, xbmcaddon, concurrent.futures, urllib3
from resources.lib import settings, streamTest
from resources.lib.streamTest import Cancelled, StreamTimeout
from resources.lib.xstreamBridge import sourcesFolder
from resources.lib import streamHistory
from resources.lib.gui.gui import cGui
from resources.lib.handler.requestHandler import cRequestHandler, quietWindows
from resources.lib.logger import logger
from resources.lib.tools import cParser
settings.init()
api_key = "86dd18b04874d9c94afadde7993d94e3"
PRIORITY_SITE = "serienstream"
MAX_FAILOVERS = 5

class ProgressDialog:
	"""Fortschritt als normales Fenster oder, je nach Einstellung, im Hintergrund.
	Das Hintergrund-Fenster kennt keinen Abbrechen-Knopf und zeigt nur eine Zeile."""
	def __init__(self):
		self._dialog = None
		self._background = False
		self._heading = ""
		self._silent = False

	def create(self, heading, message=""):
		if self._silent: return
		self.close()
		self._background = xbmcaddon.Addon().getSetting("progress_background") == "true"
		self._heading = heading
		self._dialog = xbmcgui.DialogProgressBG() if self._background else xbmcgui.DialogProgress()
		self._dialog.create(heading, message)

	def update(self, percent, message=""):
		if self._silent or not self._dialog: return
		if self._background: self._dialog.update(percent, self._heading, message.replace("\n", " | "))
		else: self._dialog.update(percent, message)

	def iscanceled(self):
		return not self._silent and bool(self._dialog) and not self._background and self._dialog.iscanceled()

	def close(self):
		if self._silent: return
		if self._dialog: self._dialog.close()
		self._dialog = None

dialog = ProgressDialog()

class PlaybackWatcher(xbmc.Player):
	"""Beobachtet, ob ein Stream in Kodi wirklich startet. Der Test kann bestehen und das Oeffnen trotzdem scheitern."""
	def __init__(self):
		super().__init__()
		self.state = None

	def reset(self):
		self.state = None

	def onAVStarted(self):
		self.state = "started"

	def onPlayBackError(self):
		self.state = "error"

	def onPlayBackStopped(self):
		self.state = self.state or "stopped"

	def onPlayBackEnded(self):
		self.state = self.state or "stopped"

	def _wait(self, seconds):
		monitor = xbmc.Monitor()
		end = time.monotonic() + seconds
		while self.state is None and time.monotonic() < end:
			if monitor.waitForAbort(0.1): return

	def failed(self):
		"""True, wenn der naechste Stream dran ist. Stoppt der Nutzer die Wiedergabe, bleibt es dabei."""
		self._wait(streamTest.LIMIT)
		if self.state == "error":
			# Kodi kann nach einem Fehler selbst weitermachen, etwa mit der naechsten Folge der Playlist.
			if self.isPlaying(): return False
			_close_error_dialog()
			return True
		if self.state is None and not xbmc.Monitor().abortRequested():
			logger.info("Stream startet nicht innerhalb von %s Sekunden" % streamTest.LIMIT)
			self.stop()
			self._wait(3)
			return True
		return False

def _close_error_dialog():
	monitor = xbmc.Monitor()
	end = time.monotonic() + 2
	while time.monotonic() < end:
		if xbmc.getCondVisibility("Window.IsActive(okdialog)"):
			xbmc.executebuiltin("Dialog.Close(okdialog,true)")
			return
		if monitor.waitForAbort(0.1): return

resolved = False
urllib3.disable_warnings()

def showFailedNotification(msg="Keine Streams gefunden"):
	logger.info(msg)
	xbmc.executebuiltin("Notification(%s,%s,%s,%s)" % ("xStream Scraper",msg,5000,xbmcaddon.Addon().getAddonInfo("icon")))
	# Laeuft schon ein Nachfolge-Versuch, ist der Aufruf von Kodi laengst beantwortet.
	if resolved: return
	o = xbmcgui.ListItem(xbmc.getInfoLabel("ListItem.Label"))
	xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, o)

def cleantitle(title):
	a = cParser.replace(r"(s\d\de\d\d|staffel \d+-\d+|\((\d{4})\))", "", title.lower())
	return cParser.replace("( |-|:)", "", a)

def _episode_number(result):
	for key, value in result.items():
		if "pisode" in key.lower():
			episode = cParser.replace("[^0-9]", "", str(value))
			if episode:
				return episode
	if result.get("mediaType") == "episode":
		for value in (result.get("sUrl"), result.get("url"), result.get("title")):
			if not value:
				continue
			is_match, episode = cParser.parseSingleResult(str(value), r"(?:episode|folge)[\s_-]*(\d+)")
			if is_match:
				return episode
	return None

def get_episodes(sources, s, e):
	episoden = []
	for count, source in enumerate(sources, 1):
		try:
			site = source["site"]
			dialog.update(int(count * 25 /len(sources)+50), "Filtere Seite %s..." % site)
			if dialog.iscanceled(): raise Cancelled()
			logger.info("Filtere %s" % site)
			for result in plugin(source) or []:
				if not result.get("quality") and source.get("quality"):
					result["quality"] = source.get("quality")
				if "pisode" in result.keys() or result.get("mediaType") == "episode":
					episode = _episode_number(result)
					if episode and int(episode) == int(e):
						episoden.append(result)
				else:
					season = result.get("season")
					if season and int(season) == int(s):
						for results in plugin(result) or []:
							if not results.get("quality") and source.get("quality"):
								results["quality"] = source.get("quality")
							if "pisode" in results.keys() or results.get("mediaType") == "episode":
								episode = _episode_number(results)
								if episode and int(episode) == int(e):
									episoden.append(results)
		except Exception as e:
			logger.error(e)
			import traceback
			logger.error(traceback.format_exc())
	return episoden
	
def get_hosters(sources, isSerie, season, episode):
	newsources, hosters, temp = sources, [], []
	if isSerie: newsources = get_episodes(sources, season, episode)
	for count, source in enumerate(newsources, 1):
		site = source["site"]
		if dialog.iscanceled(): raise Cancelled()
		dialog.update(int(count * 25 /len(newsources)+75), "Suche nach Hostern auf %s" % source["site"])
		p = plugin(source, True)
		if p:
			function = p[-1]
			del p[-1]
			for a in p:
				# Die Seite liefert jede Folge auch auf Englisch und als Ger-Sub, unter demselben Hosternamen.
				if site == PRIORITY_SITE and a.get("languageCode") != "(DE)": continue
				if not a.get("quality") and source.get("quality"):
					a["quality"] = source.get("quality")
				a["site"] = site
				a["function"] = function
				if a["link"] not in temp:
					temp.append(a["link"])
					hosters.append(a)
	dialog.close()
	return hosters

def _pluginSearch(pluginEntry, sSearchText, isSerie, oGui):
	try:
		plugin = __import__(pluginEntry["id"], globals(), locals())
		#if "vod" in pluginEntry["id"]: searchfunction = "_searchSeries" if isSerie else "_searchMovies"
		#else: searchfunction = "_search"
		searchfunction = "_search"
		function = getattr(plugin, searchfunction)(oGui, sSearchText)
	except Exception as e:
		logger.error(pluginEntry["name"] + ": search failed, Error = %s" % e)
		import traceback
		logger.error(traceback.format_exc())

def plugin(source, force = False):
	settings.aDirectory = []
	link = source.get("link")
	site = source.get("site")
	function = source.get("function")
	settings.urlparams = source
	try:
		b = __import__(site)
		if link:
			return getattr(b, function)(link)
		else: function = getattr(b, function)()
		if not force and not function: function = settings.aDirectory
		return function
	except Exception as e:
		import traceback
		logger.error(traceback.format_exc())

def searchGlobal(sSearchText, searchtitles, isSerie, _type, _id, season, episode, searchYear, siteFilter=None):
    multi = 25 if isSerie else 50
    sources = []
    aPlugins = []
    oGui = cGui()
    settings.collectMode = True
    ntitle = ""

    for w in [str(filename[:-3]) for filename in os.listdir(sourcesFolder) if " vod" not in filename and not filename.startswith('__') and filename.endswith('.py')]:
        if xbmcaddon.Addon().getSetting(w) == "true" and (not siteFilter or siteFilter(w)):
            if isSerie:
                aPlugins.append({'id': w, 'name': w.capitalize()})
            elif w != "serienstream":
                aPlugins.append({'id': w, 'name': w.capitalize()})

    dialog.create("xStream Scraper Suche gestartet ...", "Suche ...")

    def _wrapped_pluginSearch(pluginEntry):
        _pluginSearch(pluginEntry, sSearchText, isSerie, oGui)
        return pluginEntry["name"]

    with concurrent.futures.ThreadPoolExecutor() as executor:
        future_to_plugin = {executor.submit(_wrapped_pluginSearch, pluginEntry): pluginEntry for pluginEntry in aPlugins}
        for count, future in enumerate(concurrent.futures.as_completed(future_to_plugin)):
            pluginEntry = future_to_plugin[future]
            try:
                plugin_name = future.result()
                logger.info("Searching for %s at %s" % (sSearchText, plugin_name))
                dialog.update(int(count * 25 / len(aPlugins)), "%s %s" % (plugin_name, " Suche abgeschlossen"))
                if dialog.iscanceled():
                    raise Cancelled()
            except Exception as e:
                logger.error(f"Fehler bei Plugin {pluginEntry['name']}: {e}")

    settings.collectMode = False
    total = len(oGui.searchResults)
    if total == 0:
        return []

    for count, result in enumerate(oGui.searchResults, 1):
        settings.skip = "Ok"

        def set_skip(msg):
            if settings.skip == "Ok":
                settings.skip = msg

        title, originaltitle, language, quality, mediaType, year = cleantitle(result.get("title")), result.get("title"), result.get("language"), result.get("quality"), result.get("mediaType"), result.get("year")

        if not year and (' (19' in title or ' (20' in title):
            isMatch, aYear = cParser.parse(title, r'(.*?)\(((19\d{2}|20\d{2}))\)')
            if isMatch:
                title = aYear[0][0].strip()
                year = aYear[0][1]

        if not year and ('*19' in title or '*20' in title):
            isMatch, aYear = cParser.parse(title, r'(.*?)\*((19\d{2}|20\d{2}))\*')
            if isMatch:
                title = aYear[0][0].strip()
                year = aYear[0][1]

        if dialog.iscanceled():
            raise Cancelled()

        if language and language.lower() not in ["ger", "de", "deutsch"]:
            set_skip(" Wrong Language")

        if isSerie and mediaType == "movie":
            set_skip(" Wrong Media")

        if isSerie:
            isMatch, found = cParser.parseSingleResult(title, r"(season\d+|staffel\d+)")
            if isMatch:
                title = title.replace(found, "")
                ok, aMatches = cParser.parseSingleResult(found, r"\d+")
                if ok and int(season) != int(aMatches):
                    set_skip(" Wrong Season")

        if not isSerie and mediaType and mediaType in ["tvshow", "series", "episode", "season"]:
            set_skip(" Wrong Media")

        if not isSerie and year and int(searchYear) != 0 and int(year) != int(searchYear):
            set_skip(" Wrong Year")

        if not isSerie and year and int(searchYear) != 0 and int(year) == int(searchYear):
            pass
        else:
            if api_key:
                if cleantitle(title) not in searchtitles:
                    set_skip(" Wrong Name")
            elif cleantitle(title) not in cleantitle(sSearchText):
                set_skip(" Wrong Name")

        if "filmpalast" in result.get("site"):
            if ntitle == title:
                set_skip(" Duplicate")
            else:
                ntitle = title

        dialog.update(int(count * multi / total + 25), "%s von %s\n%s: %s" % (count, total, settings.skip, originaltitle))
        if settings.skip == "Ok":
            sources.append(result)

    return sources

def get_details(_type, _id):
	url = "https://api.themoviedb.org/3/%s/%s?api_key=%s&language=de&region=DE&append_to_response=alternative_titles,external_ids" % (_type, _id, api_key)
	oRequest = cRequestHandler(url)
	oRequest.cacheTime = 60 * 60 * 24 * 14
	return oRequest.requestJson()

def _extract_external_ids(data):
	if not isinstance(data, dict):
		return None, None
	ext = data.get("external_ids")
	if not isinstance(ext, dict):
		ext = {}
	imdb_id = data.get("imdb_id") or ext.get("imdb_id")
	tvdb_id = data.get("tvdb_id") or ext.get("tvdb_id")
	return imdb_id, tvdb_id

def get_episode_title(_id, season, episode):
	if not _id or not season or not episode:
		return None
	try:
		url = "https://api.themoviedb.org/3/tv/%s/season/%s/episode/%s?api_key=%s&language=de" % (_id, int(season), int(episode), api_key)
		oRequest = cRequestHandler(url)
		oRequest.cacheTime = 60 * 60 * 24 * 14
		ep_data = oRequest.requestJson()
		if isinstance(ep_data, dict) and ep_data.get("name"):
			return ep_data.get("name")
	except Exception:
		pass
	return None

def _get_preload_cache(key, pop=False):
	try:
		win = xbmcgui.Window(10000)
		prop_name = f"xstream.preload.{key}"
		raw = win.getProperty(prop_name)
		if pop and raw:
			win.clearProperty(prop_name)
		if not raw:
			return None
		entry = json.loads(raw)
		ts = float(entry.get("ts", 0))
		if time.time() - ts >= 7200:
			win.clearProperty(prop_name)
			return None
		cand = entry.get("candidate") or {}
		url = entry.get("url")
		if url:
			return cand, url, ts
	except Exception:
		pass
	return None

def _set_preload_cache(key, candidate, url):
	try:
		payload = {
			"candidate": {
				"site": candidate.get("site"),
				"name": candidate.get("name"),
				"link": candidate.get("link"),
			},
			"url": url,
			"ts": time.time(),
		}
		xbmcgui.Window(10000).setProperty(f"xstream.preload.{key}", json.dumps(payload))
	except Exception:
		pass

def pre_resolve(_type, _id, season, episode):
	if _type != "tv": return
	key = "tv.%s.%s.%s" % (_id, season, episode)
	if _get_preload_cache(key): return
	dialog._silent = True
	try:
		with quietWindows():
			data = get_details(_type, _id)
			if not data: return
			name, releaseDate = data.get("name"), data.get("first_air_date")
			if not name or not releaseDate: return
			mirrors = []
			if xbmcaddon.Addon().getSetting('vavoo') == 'true':
				param = _vavoo_param(_type, _id, name, season, episode)
				mirrors = _vavoo_mirrors(param)
			results = data.get("alternative_titles", {}).get("results")
			searchtitles = [a["title"] for a in results] if results else []
			searchtitles.append(name)
			original = data.get("original_name") or data.get("original_title")
			if original: searchtitles.append(original)
			titles = [cleantitle(a) for a in searchtitles]
			hasPriority = xbmcaddon.Addon().getSetting(PRIORITY_SITE) == "true"
			failures = streamHistory.Failures(key)
			usedStreams = streamHistory.used(key)
			search_year = int(releaseDate[:4]) if releaseDate and len(releaseDate) >= 4 else 0
			def find_sites(siteFilter):
				sources = searchGlobal(name.split(":")[0], titles, True, _type, _id, season, episode, search_year, siteFilter)
				return get_hosters(sources, True, season, episode) if sources else []
			priority = find_sites(lambda site: site == PRIORITY_SITE) if hasPriority else mirrors
			queue = [c for c in priority if streamHistory.streamId(c) not in usedStreams]
			if not queue and mirrors: queue = mirrors
			monitor = xbmc.Monitor()
			def test_candidates(candidates):
				for candidate in candidates:
					if monitor.abortRequested(): return True
					if failures.has(candidate): continue
					try:
						url = streamTest.runLimited(lambda c=candidate: _test(c), cancelled=monitor.abortRequested)
						if url:
							_set_preload_cache(key, candidate, url)
							logger.info("Autoplay-Vorauswahl erfolgreich für %s: %s" % (key, candidate.get("name")))
							return True
					except Exception:
						continue
				return False
			if not test_candidates(queue):
				other_hosters = find_sites((lambda s: s != PRIORITY_SITE) if hasPriority else None)
				fallback_queue = streamHistory.order(other_hosters + [c for c in mirrors if c not in queue], usedStreams, failures.has)
				test_candidates(fallback_queue)
	except Exception as e:
		logger.info("Fehler bei pre_resolve: %s" % e)
	finally:
		dialog._silent = False

_HOSTER_PRIO = {
	"voe": 1, "vavoo": 1, "filemoon": 2, "streamwish": 2, "vidmoly": 2,
	"luluvdo": 2, "speedfiles": 2, "vidoza": 3, "streamtape": 3, "doodstream": 4, "dood": 4,
}
_HOSTER_DEFAULT_QUAL = {
	"filemoon": "1080p", "voe": "HD", "vavoo": "HD", "streamwish": "HD", "vidmoly": "HD",
}
_HOSTER_DOMAINS = {
	"voe": "voe.sx", "filemoon": "filemoon.sx", "streamwish": "streamwish.to",
	"vidmoly": "vidmoly.to", "luluvdo": "luluvdo.com", "speedfiles": "speedfiles.net",
	"vidoza": "vidoza.net", "streamtape": "streamtape.com", "doodstream": "dood.li", "dood": "dood.li",
}

def _hoster_match(name, table, default=None):
	low = str(name or "").lower()
	for k, v in table.items():
		if k in low:
			return v
	return default

def _ping_target(c):
	link = str(c.get("link") or "")
	name = str(c.get("name") or "")
	if "://" in link:
		return link
	if "." in name:
		return name
	return _hoster_match(name, _HOSTER_DOMAINS, "") or ""

def _ping_candidates(candidates):
	targets = {}
	for c in candidates:
		if c.get("_ping_checked"):
			continue
		target = _ping_target(c)
		if target:
			targets[target] = None
	if targets:
		with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
			future_map = {executor.submit(streamTest.ping_host, t): t for t in targets}
			for fut in concurrent.futures.as_completed(future_map):
				t = future_map[fut]
				try: targets[t] = fut.result()
				except Exception: targets[t] = None
	for c in candidates:
		if c.get("_ping_checked"):
			continue
		target = _ping_target(c)
		c["_ping_ms"] = targets.get(target)
		c["_ping_checked"] = True

def _rank_and_format_candidates(candidates, key):
	_ping_candidates(candidates)
	failures = streamHistory.Failures(key)
	used_streams = set(streamHistory.used(key))

	def sort_key(c):
		is_failed = failures.has(c)
		ping_ms = c.get("_probe_ms") if c.get("_probe_ms") is not None else c.get("_ping_ms")
		probe_ok = c.get("_probe_ok")
		probe_rank = 0 if probe_ok is True else (2 if (probe_ok is False or is_failed) else 1)
		status_tier = 0 if (ping_ms is not None and ping_ms < 280) else (1 if (ping_ms is None or ping_ms <= 650) else 2)
		host_prio = _hoster_match(c.get("name") or c.get("site"), _HOSTER_PRIO, 5)
		return (probe_rank, status_tier, host_prio, ping_ms if ping_ms is not None else 350)

	ranked = sorted(candidates, key=sort_key)
	labels = []
	for i, c in enumerate(ranked, 1):
		h = c.get("name") or "Stream"
		site = c.get("site", "Online").capitalize()
		lang = c.get("languageCode") or ""
		is_failed = failures.has(c)
		is_used = streamHistory.streamId(c) in used_streams
		probe_ok = c.get("_probe_ok")
		ping_ms = c.get("_probe_ms") if c.get("_probe_ms") is not None else c.get("_ping_ms")

		if probe_ok is True:
			badge = "🟢 ✅"
		elif probe_ok is False:
			badge = "🔴 ❌"
		elif is_failed or (ping_ms is not None and ping_ms > 650):
			badge = "🔴"
		elif ping_ms is not None and ping_ms < 280:
			badge = "🟢"
		else:
			badge = "🟡"

		qual = c.get("_probe_res") or streamTest.detect_resolution(
			url=str(c.get("link", "")),
			hint=f"{c.get('quality', '')} {c.get('name', '')} {c.get('title', '')}"
		) or _hoster_match(h, _HOSTER_DEFAULT_QUAL, "")
		qual_str = f" • {qual}" if qual else ""
		ping_str = f" • {ping_ms}ms" if ping_ms is not None else ""
		lang_str = f" {lang}" if lang else ""
		if probe_ok is True:
			note = " [Geprüft]"
		elif probe_ok is False:
			note = " [Defekt]"
		elif is_used:
			note = " [Bereits gespielt]"
		elif is_failed:
			note = " [Fehlerhaft]"
		else:
			note = ""
		labels.append(f"{badge} {i}. [{h}{qual_str}{ping_str}] {site}{lang_str}{note}")
	return ranked, labels

def _test_with_probe(candidate, limit=streamTest.LIMIT):
	def _work():
		deadline = time.monotonic() + limit
		url = _resolve(candidate)
		if not isinstance(url, str) or not url:
			return None, "", None
		hint = f"{candidate.get('quality', '')} {candidate.get('name', '')} {candidate.get('title', '')}"
		res, ms = streamTest.probe(url, deadline=deadline, hint=hint)
		return url, res, ms
	return streamTest.runLimited(_work, limit=limit, cancelled=_cancelled)

def _wait_progress_closed():
	monitor = xbmc.Monitor()
	deadline = time.monotonic() + 1.0
	while xbmc.getCondVisibility("Window.IsVisible(progressdialog)") and time.monotonic() < deadline:
		if monitor.waitForAbort(0.05):
			return
	monitor.waitForAbort(0.2)

def select_and_play(_type, _id, season, episode, resume_time=None):
	with quietWindows():
		data = get_details(_type, _id)
		if not data: return showFailedNotification("TMDB nicht erreichbar")
		if _type == "tv": isSerie, name, releaseDate = True, data["name"], data["first_air_date"]
		else: isSerie, name, releaseDate = False, data["title"], data["release_date"]
		ep_title = get_episode_title(_id, season, episode) if isSerie else None
		imdb_id, tvdb_id = _extract_external_ids(data)
		media_meta = {
			'type': _type,
			'tmdb_id': _id,
			'season': season,
			'episode': episode,
			'title': name,
			'episode_title': ep_title,
			'year': releaseDate[:4] if releaseDate else None,
			'imdb': imdb_id,
			'tvdb': tvdb_id,
		}
		if resume_time:
			media_meta['resume_time'] = resume_time
		dialog.create("Suche Quellen...", "Sammle & prüfe verfügbare Streams...")
		mirrors = []
		if xbmcaddon.Addon().getSetting('vavoo') == 'true':
			param = _vavoo_param(_type, _id, name, season, episode)
			mirrors = _vavoo_mirrors(param)
		results = data.get("alternative_titles", {}).get("results")
		searchtitles = [a["title"] for a in results] if results else []
		searchtitles.append(name)
		original = data.get("original_name") or data.get("original_title")
		if original: searchtitles.append(original)
		titles = [cleantitle(a) for a in searchtitles]
		search_year = int(releaseDate[:4]) if releaseDate and len(releaseDate) >= 4 else 0
		sources = searchGlobal(name.split(":")[0], titles, isSerie, _type, _id, season, episode, search_year)
		hosters = get_hosters(sources, isSerie, season, episode) if sources else []
		dialog.close()
		candidates = mirrors + hosters
		if not candidates:
			return showFailedNotification("Keine Streams gefunden")
		key = "tv.%s.%s.%s" % (_id, season, episode) if isSerie else "movie.%s" % _id
		header = f"Stream wählen: {name}"
		if isSerie: header += f" S{season:02d}E{episode:02d}"

		while True:
			ranked, labels = _rank_and_format_candidates(candidates, key)
			menu_items = ["⚡ [Live-Speedtest: Alle Streams auflösen & echte Auflösung messen]"] + labels
			_wait_progress_closed()
			chosen = xbmcgui.Dialog().select(header, menu_items)
			if chosen < 0:
				if len(sys.argv) > 1 and sys.argv[1].isdigit() and int(sys.argv[1]) > 0:
					xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
				if resume_time and xbmc.getCondVisibility("Player.Paused"):
					xbmc.Player().pause()
				return
			if chosen == 0:
				to_test = [c for c in ranked if "_probe_ok" not in c]
				if not to_test:
					xbmcgui.Dialog().notification("Live-Speedtest", "Alle Streams wurden bereits geprüft.", xbmcgui.NOTIFICATION_INFO, 2000)
					continue
				dialog.create("Live-Benchmark läuft...", "Messe reale Auflösung & Speed aller Streams...")
				try:
					for idx, cand in enumerate(to_test, 1):
						if dialog.iscanceled():
							break
						dialog.update(int(idx * 100 / len(to_test)), f"Prüfe {idx}/{len(to_test)}: {cand.get('name')} ({cand.get('site')})")
						try:
							url, res, ms = _test_with_probe(cand, limit=5)
							if url:
								cand["_resolved_url"] = url
								cand["_probe_res"] = res
								cand["_probe_ms"] = ms
								cand["_probe_ok"] = True
							else:
								cand["_probe_ok"] = False
						except Exception:
							cand["_probe_ok"] = False
				finally:
					dialog.close()
				continue

			candidate = ranked[chosen - 1]
			url = candidate.get("_resolved_url")
			res = candidate.get("_probe_res")
			ms = candidate.get("_probe_ms")
			if not url:
				dialog.create("Teste ausgewählten Stream...", f"{candidate.get('name')} ({candidate.get('site')})")
				try:
					url, res, ms = _test_with_probe(candidate)
				except Exception:
					url, res, ms = None, "", None
				finally:
					dialog.close()
			if not url:
				candidate["_probe_ok"] = False
				xbmcgui.Dialog().notification("Stream-Fehler", "Dieser Stream funktioniert leider nicht.", xbmcgui.NOTIFICATION_WARNING)
				continue
			streamHistory.remember(key, candidate)
			info_parts = [p for p in (res, f"{ms}ms" if ms is not None else "") if p]
			info_suffix = (" • " + " • ".join(info_parts)) if info_parts else ""
			xbmcgui.Dialog().notification("▶️ Stream gestartet", f"{candidate.get('name')} ({candidate.get('site')}){info_suffix}", xbmcgui.NOTIFICATION_INFO, 2500)
			logger.info("Spiele manuell ausgewählten Stream: %s" % url)
			return _play(url, media_meta)

def play(_type, _id, season, episode):
	# Keine blockierenden Fehlerfenster von xStream, solange der Scraper automatisch sucht.
	with quietWindows():
		try:
			return _search_and_play(_type, _id, season, episode)
		except Cancelled:
			dialog.close()
			return showFailedNotification("Abgebrochen")

def _cancelled():
	return dialog.iscanceled() or xbmc.Monitor().abortRequested()

def _vavoo_param(_type, _id, name, season, episode):
	if _type == "movie": return {"id": "movie.%s" %_id, "n":name, "find":"true"}
	return {"id": "series.%s" %_id, "n":name, "s": season, "e": episode, "find":"true"}

def _vavoo_mirrors(param):
	from vavoo import vjackson
	try:
		mirrors = streamTest.runLimited(lambda: vjackson.get_mirrors(param), cancelled=_cancelled) or []
	except Exception as e:
		logger.error("VAVOO: %s" % e)
		return []
	return [{"site": "vavoo", "name": a["hoster"], "link": a["url"], "mirror": a} for a in mirrors]

def _manual_vavoo():
	# Stream-Auswahl von Hand in den VAVOO-Einstellungen: dann entscheidet der Nutzer, nicht die Reihenfolge.
	return xbmcaddon.Addon("plugin.video.vavooto").getSetting("stream_select") == "0"

def _resolve(candidate):
	if candidate.get("mirror"):
		from vavoo import vjackson
		return vjackson.resolve(candidate["mirror"])
	if candidate.get("resolved"): return candidate["link"]
	stream = plugin(candidate, True)[0]
	if stream.get("resolved"): return stream["streamUrl"]
	import resolveurl as resolver
	return resolver.resolve(stream["streamUrl"])

def _test(candidate):
	"""Aufloesen und pruefen teilen sich dasselbe Zeitlimit. Liefert die spielbare URL oder None."""
	deadline = time.monotonic() + streamTest.LIMIT
	url = _resolve(candidate)
	if not isinstance(url, str) or not url: return None
	streamTest.check(url, deadline)
	return url

def _first_working(queue, tried, failures, skipFailed=False):
	"""Testet die Warteschlange der Reihe nach und liefert (Kandidat, URL) des ersten funktionierenden.
	Getestete Kandidaten verlassen die Schlange, ein zweiter Aufruf macht also beim naechsten weiter.
	skipFailed laesst kuerzlich gescheiterte aus, sie kommen spaeter ueber die Gesamtliste dran."""
	total = len(queue)
	if not total: return None, None
	dialog.create("Suche gestartet ...", "Teste Streams")
	import resolveurl # Der erste Import dauert und soll nicht vom Limit des ersten Streams abgehen.
	timeout = socket.getdefaulttimeout()
	socket.setdefaulttimeout(streamTest.LIMIT) # Damit auch aufgegebene Tests von selbst enden.
	try:
		count = 0
		while queue:
			candidate = queue.pop(0)
			count += 1
			if skipFailed and failures.has(candidate): continue
			tried.append(candidate)
			dialog.update(int(count/total*100), "Teste Stream %s/%s\nSeite: %s\nLink: %s" % (count, total, candidate["site"], candidate["link"]))
			if _cancelled(): raise Cancelled()
			try:
				url = streamTest.runLimited(lambda c=candidate: _test(c), cancelled=_cancelled)
			except StreamTimeout as e:
				logger.info("Stream uebersprungen (%s): %s" % (e, candidate["link"]))
				failures.timedOut(candidate)
				# Denselben Hoster nicht noch einmal abwarten, solange es andere Streams gibt.
				queue.sort(key=failures.has)
				continue
			except Exception as e:
				logger.info("Stream defekt (%s): %s" % (e, candidate["link"]))
				failures.broken(candidate)
				continue
			if url: return candidate, url
			logger.info("Stream nicht aufloesbar (%s): %s" % (candidate["site"], candidate["link"]))
			failures.broken(candidate)
	finally:
		socket.setdefaulttimeout(timeout)
		dialog.close()
	return None, None

def _search_and_play(_type, _id, season, episode):
	data = get_details(_type, _id)
	if not data: return showFailedNotification("TMDB nicht erreichbar")
	if _type == "tv": isSerie, name, releaseDate = True, data["name"], data["first_air_date"]
	else: isSerie, name, releaseDate = False, data["title"], data["release_date"]
	ep_title = get_episode_title(_id, season, episode) if isSerie else None
	imdb_id, tvdb_id = _extract_external_ids(data)
	media_meta = {
		'type': _type,
		'tmdb_id': _id,
		'season': season,
		'episode': episode,
		'title': name,
		'episode_title': ep_title,
		'year': releaseDate[:4] if releaseDate else None,
		'imdb': imdb_id,
		'tvdb': tvdb_id,
	}
	key = "tv.%s.%s.%s" % (_id, season, episode) if isSerie else "movie.%s" % _id
	cached = _get_preload_cache(key, pop=True)
	if cached:
		cand, preloaded_url, _ = cached
		logger.info("Nutze im Hintergrund vorbereiteten Autoplay-Stream fuer %s: %s" % (key, preloaded_url))
		streamHistory.remember(key, cand)
		return _play(preloaded_url, media_meta)
	mirrors = []
	if xbmcaddon.Addon().getSetting('vavoo') == 'true':
		param = _vavoo_param(_type, _id, name, season, episode)
		if _manual_vavoo():
			from vavoo import vjackson
			url = vjackson.get(param)
			if url: return _play(url, media_meta)
		else:
			mirrors = _vavoo_mirrors(param)
	# Pro Film bzw. Folge: nur wer genau denselben Titel noch einmal startet, bekommt einen anderen Stream.
	usedStreams = streamHistory.used(key)
	tried = []
	results = data.get("alternative_titles", {}).get("results")
	searchtitles = [a["title"] for a in results] if results else []
	searchtitles.append(name)
	# Der deutsche TMDb-Titel kann einen Zusatz haben ("MobLand: Familie bis aufs Blut"), die Seite fuehrt das Original.
	original = data.get("original_name") or data.get("original_title")
	if original: searchtitles.append(original)
	titles = [cleantitle(a) for a in searchtitles]
	def find(siteFilter):
		sources = searchGlobal(name.split(":")[0], titles, isSerie, _type, _id, season, episode, int(releaseDate[:4]), siteFilter)
		hosters = get_hosters(sources, isSerie, season, episode) if sources else []
		dialog.close()
		return sources, hosters
	def fresh(candidates):
		return [c for c in candidates if streamHistory.streamId(c) not in usedStreams]
	hasPriority = isSerie and xbmcaddon.Addon().getSetting(PRIORITY_SITE) == "true"
	failure = ["Keine Streams gefunden"]
	failures = streamHistory.Failures(key)
	def streams():
		priority = find(lambda site: site == PRIORITY_SITE)[1] if hasPriority else mirrors if not isSerie else []
		queue = fresh(priority)
		while True:
			candidate, url = _first_working(queue, tried, failures, True)
			if not url: break
			yield candidate, url
		sources, hosters = find((lambda site: site != PRIORITY_SITE) if hasPriority else None)
		queue = streamHistory.order(hosters + [c for c in priority + mirrors if c not in tried], usedStreams, failures.has)
		if not queue and not tried: failure[0] = "keine Hoster" if sources else "keine Quellen"
		while True:
			candidate, url = _first_working(queue, tried, failures)
			if not url: break
			yield candidate, url
	label = xbmc.getInfoLabel("ListItem.Label")
	watcher = PlaybackWatcher()
	attempts = 0
	for candidate, url in streams():
		logger.info("Spiele :%s" % url)
		watcher.reset()
		if attempts: _replay(watcher, url, label, media_meta)
		else: _play(url, media_meta)
		streamHistory.remember(key, candidate)
		failures.worked(candidate)
		attempts += 1
		if not watcher.failed(): return
		logger.info("Stream startet nicht in Kodi (%s): %s" % (candidate["site"], candidate["link"]))
		if attempts > MAX_FAILOVERS: break
	showFailedNotification(failure[0])

def _listitem(url, label, meta=None):
	o = xbmcgui.ListItem(label)
	o.setProperty("IsPlayable", "true")
	if meta:
		try:
			info_tag = o.getVideoInfoTag()
			is_tv = meta.get('type') == 'tv'
			ep_title = (meta.get('episode_title') or meta.get('title')) if is_tv else meta.get('title')
			info_tag.setMediaType('episode' if is_tv else 'movie')
			if ep_title:
				info_tag.setTitle(ep_title)
			if meta.get('tmdb_id'):
				info_tag.setUniqueID(str(meta['tmdb_id']), 'tmdb')
				if is_tv:
					info_tag.setUniqueID(str(meta['tmdb_id']), 'tvshow.tmdb')
			if meta.get('imdb'):
				info_tag.setUniqueID(str(meta['imdb']), 'imdb')
				info_tag.setIMDBNumber(str(meta['imdb']))
				if is_tv:
					info_tag.setUniqueID(str(meta['imdb']), 'tvshow.imdb')
			if meta.get('tvdb'):
				info_tag.setUniqueID(str(meta['tvdb']), 'tvdb')
				if is_tv:
					info_tag.setUniqueID(str(meta['tvdb']), 'tvshow.tvdb')
			if is_tv:
				if meta.get('season'):
					info_tag.setSeason(int(meta['season']))
			if is_tv:
				if meta.get('episode'):
					info_tag.setEpisode(int(meta['episode']))
			if is_tv:
				if meta.get('title'):
					info_tag.setTvShowTitle(meta['title'])
			if meta.get('year'):
				try: info_tag.setYear(int(meta['year']))
				except: pass
			infodict = {
				'mediatype': 'episode' if is_tv else 'movie',
				'title': ep_title or label,
			}
			if is_tv:
				infodict['tvshowtitle'] = meta.get('title') or label
				if meta.get('season'): infodict['season'] = int(meta['season'])
				if meta.get('episode'): infodict['episode'] = int(meta['episode'])
			if meta.get('year'):
				try: infodict['year'] = int(meta['year'])
				except: pass
			o.setInfo('video', infodict)
			if meta.get('resume_time') and float(meta['resume_time']) > 0:
				r_time = float(meta['resume_time'])
				try:
					r_total = float(meta.get('total_time') or 0)
				except (TypeError, ValueError):
					r_total = 0.0
				if r_total <= r_time:
					r_total = max(r_time + 600.0, 3600.0)
				# Kodi 21 CBookmark::IsSet() requires totalTimeInSeconds > 0.0!
				info_tag.setResumePoint(r_time, r_total)
				o.setProperty('StartOffset', str(r_time))
				o.setProperty('ResumeTime', str(r_time))
				o.setProperty('TotalTime', str(r_total))
			elif meta.get('play_from_start'):
				info_tag.setResumePoint(0.0, 0.0)
				o.setProperty('StartOffset', '0')
				o.setProperty('ResumeTime', '0')
		except Exception as e:
			logger.info("Fehler beim Setzen von VideoInfoTag: %s" % e)
	if ".m3u8" in url:
		o.setProperty("inputstream", "inputstream.adaptive")
		o.setProperty('inputstream.adaptive.config', '{"ssl_verify_peer":false}')
		if "|" in url:
			url, headers = url.split("|")
			o.setProperty('inputstream.adaptive.common_headers', headers)
			o.setProperty('inputstream.adaptive.stream_headers', headers)
	o.setPath(url)
	return o, url

def _update_tmdbhelper_playerstring(meta):
	if not isinstance(meta, dict) or not meta.get('tmdb_id'):
		return
	try:
		is_tv = meta.get('type') == 'tv'
		payload = {
			'tmdb_type': 'episode' if is_tv else 'movie',
			'tmdb_id': str(meta['tmdb_id']),
		}
		if meta.get('imdb'):
			payload['imdb_id'] = str(meta['imdb'])
		if meta.get('tvdb'):
			payload['tvdb_id'] = str(meta['tvdb'])
		if is_tv:
			season = int(meta.get('season') or 0)
			episode = int(meta.get('episode') or 0)
			if season <= 0 or episode <= 0:
				return
			payload['season'] = season
			payload['episode'] = episode
		xbmcgui.Window(10000).setProperty('TMDbHelper.PlayerInfoString', json.dumps(payload))
	except Exception:
		pass

def _publish_pending_seek(meta, mode, target=0.0, total=0.0):
	"""Hand off resume/start enforcement to the persistent TMDbHelper PlayerMonitor service."""
	try:
		is_tv = isinstance(meta, dict) and meta.get('type') == 'tv'
		payload = {
			'mode': mode,
			'target': float(target or 0.0),
			'total': float(total or 0.0),
			'tmdb_type': 'episode' if is_tv else 'movie',
			'tmdb_id': str(meta.get('tmdb_id') or '') if isinstance(meta, dict) else '',
			'season': int(meta['season']) if (is_tv and meta.get('season')) else None,
			'episode': int(meta['episode']) if (is_tv and meta.get('episode')) else None,
			'ts': time.time(),
		}
		xbmcgui.Window(10000).setProperty('xstream.pending_seek', json.dumps(payload))
	except Exception:
		pass

def _apply_resume_context(meta):
	"""Resolve resume vs. play-from-start intent once and store it in-place so failover _replay() keeps it."""
	if not isinstance(meta, dict):
		return {}
	win = xbmcgui.Window(10000)
	argv_from_start = any(str(a).lower() == 'resume:false' for a in sys.argv[1:])
	raw_from_start = win.getProperty('xstream.play_from_start')
	raw_target_resume = win.getProperty('xstream.target_resume')
	win.clearProperty('xstream.play_from_start')
	win.clearProperty('xstream.target_resume')

	if not meta.get('resume_time') and not meta.get('play_from_start'):
		# Check explicit xstream.target_resume FIRST: Kodi can pass resume:false to the nested
		# xstreamscraper plugin even when the user chose "Resume" in TMDbHelper.
		parsed_resume = False
		if raw_target_resume and "|" in raw_target_resume:
			try:
				parts = raw_target_resume.split("|")
				if len(parts) >= 3:
					r_val, r_total, r_ts = float(parts[0]), float(parts[1]), float(parts[2])
				else:
					r_val, r_total, r_ts = float(parts[0]), 0.0, float(parts[1])
				if (time.time() - r_ts) < 90 and r_val > 0:
					meta['resume_time'] = r_val
					if r_total > 0:
						meta['total_time'] = r_total
					parsed_resume = True
			except Exception:
				pass
		if not parsed_resume:
			from_start_fresh = False
			if raw_from_start:
				try:
					from_start_fresh = (time.time() - float(raw_from_start)) < 90
				except (TypeError, ValueError):
					from_start_fresh = False
			if argv_from_start or from_start_fresh:
				meta['play_from_start'] = True

	target_resume = float(meta['resume_time']) if (meta.get('resume_time') and float(meta['resume_time']) > 0) else 0.0
	target_total = float(meta['total_time']) if (meta.get('total_time') and float(meta['total_time']) > 0) else 0.0
	force_zero = bool(meta.get('play_from_start')) and target_resume <= 0
	if target_resume > 0:
		_publish_pending_seek(meta, 'resume', target=target_resume, total=target_total)
	elif force_zero:
		_publish_pending_seek(meta, 'start', target=0.0, total=0.0)
	return meta

def _enforce_playback_offset(target=0.0, force_zero=False):
	# Only needed as fallback if TMDbHelper's persistent PlayerMonitor service is not running.
	try:
		if xbmcgui.Window(10000).getProperty('TMDbHelper.ServiceStarted') == 'True':
			return
	except Exception:
		pass
	import threading
	def _worker():
		try:
			player = xbmc.Player()
			monitor = xbmc.Monitor()
			deadline = time.monotonic() + 8.0
			while time.monotonic() < deadline and not monitor.abortRequested():
				if player.isPlayingVideo() and (player.getTotalTime() > 0 or player.getTime() >= 0.5):
					if force_zero:
						check_end = time.monotonic() + 2.0
						while time.monotonic() < check_end and not monitor.abortRequested():
							if player.isPlayingVideo() and player.getTime() > 15.0:
								player.seekTime(0.0)
								break
							if monitor.waitForAbort(0.2):
								break
					elif target > 0 and player.getTime() < target - 5:
						player.seekTime(target)
					break
				if monitor.waitForAbort(0.25):
					break
		except Exception:
			pass
	threading.Thread(target=_worker, daemon=True).start()

def _play(url, meta=None):
	global resolved
	meta = _apply_resume_context(meta if isinstance(meta, dict) else {})
	label = xbmc.getInfoLabel("ListItem.Label")
	if not label and meta:
		label = meta.get("title", "")
	_update_tmdbhelper_playerstring(meta)
	o, path = _listitem(url, label, meta)
	resolved = True
	target_resume = float(meta['resume_time']) if (meta.get('resume_time') and float(meta['resume_time']) > 0) else 0.0
	force_zero = bool(meta.get('play_from_start')) and target_resume <= 0
	if target_resume > 0 or force_zero:
		_enforce_playback_offset(target=target_resume, force_zero=force_zero)
	if len(sys.argv) > 1 and sys.argv[1].isdigit() and int(sys.argv[1]) > 0:
		xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, o)
	else:
		player = xbmc.Player()
		player.play(path, o)

def _replay(player, url, label, meta=None):
	# Der Aufruf von Kodi ist schon mit dem gescheiterten Stream beantwortet, also direkt abspielen.
	meta = _apply_resume_context(meta if isinstance(meta, dict) else {})
	_update_tmdbhelper_playerstring(meta)
	o, path = _listitem(url, label, meta)
	player.play(path, o)
