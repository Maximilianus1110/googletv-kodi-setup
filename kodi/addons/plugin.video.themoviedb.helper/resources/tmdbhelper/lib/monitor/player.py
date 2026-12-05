from xbmc import Player, Monitor
from jurialmunkey.ftools import cached_property
from tmdbhelper.lib.monitor.images import ImageFunctions
from tmdbhelper.lib.monitor.common import CommonMonitorFunctions
from tmdbhelper.lib.addon.plugin import get_condvisibility, get_infolabel, get_setting
from tmdbhelper.lib.monitor.scrobbler import PlayerScrobblerFactory


class PlayerItem():
    def __init__(self, parent):
        self._parent = parent

    @cached_property
    def baseitem(self):
        if not self._parent.isPlayingVideo():
            return
        item_data = self._parent.lidc.get_item(
            self._parent.tmdb_type,
            self._parent.tmdb_id,
            self._parent.season,
            self._parent.episode)

        try:
            return {
                'listitem': item_data,
                'artwork': item_data['art'],
            }
        except (KeyError, AttributeError, TypeError):
            return {}

    @cached_property
    def details(self):
        if not self.baseitem:
            return {}
        return self.baseitem['listitem']

    @cached_property
    def artwork(self):
        if not self.baseitem:
            return {}
        return self.baseitem['artwork']

    @cached_property
    def meta(self):
        info_tag = self.get_player_info_tag()

        if not info_tag:
            return {}

        meta = {}
        meta['DbId'] = info_tag.getDbId()
        meta['MediaType'] = info_tag.getMediaType()
        meta['Title'] = info_tag.getTitle()
        meta['Year'] = info_tag.getYear()

        if self._parent.isPlayingVideo():
            meta['IMDBNumber'] = info_tag.getIMDBNumber()
            meta['TVShowTitle'] = info_tag.getTVShowTitle()
            meta['Season'] = info_tag.getSeason()
            meta['Episode'] = info_tag.getEpisode()
            meta['UniqueID.tvshow.tmdb'] = info_tag.getUniqueID('tvshow.tmdb')
            meta['UniqueID.tmdb'] = info_tag.getUniqueID('tmdb')
            meta['UniqueID.tvshow.tvdb'] = info_tag.getUniqueID('tvshow.tvdb')
            meta['UniqueID.tvdb'] = info_tag.getUniqueID('tvdb')
            meta['UniqueID.tvshow.imdb'] = info_tag.getUniqueID('tvshow.imdb')
            meta['UniqueID.imdb'] = info_tag.getUniqueID('imdb')

        return meta

    def get_player_info_tag(self):
        if self._parent.isPlayingVideo():
            return self._parent.getVideoInfoTag()
        if self._parent.isPlayingAudio():
            return self._parent.getMusicInfoTag()

    @property
    def dbtype(self):
        return self.meta.get('MediaType')

    @property
    def dbid(self):
        return self.meta.get('DbId')

    @property
    def imdb_id(self):
        if self.dbtype == 'episode':
            return self.meta.get('UniqueID.tvshow.imdb') or self.meta.get('IMDBNumber') or self.meta.get('UniqueID.imdb')
        return self.meta.get('IMDBNumber') or self.meta.get('UniqueID.imdb')

    @property
    def tvdb_id(self):
        if self.dbtype == 'episode':
            return self.meta.get('UniqueID.tvshow.tvdb') or self.meta.get('UniqueID.tvdb')
        return self.meta.get('UniqueID.tvdb')

    @property
    def query(self):
        if self.dbtype == 'episode':
            return self.meta.get('TVShowTitle')
        return self.meta.get('Title')

    @property
    def year(self):
        if self.dbtype == 'episode':
            return
        return self.meta.get('Year')

    @property
    def episode_year(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Year')

    @property
    def season(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Season')

    @property
    def episode(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Episode')

    @property
    def tmdb_type(self):
        if self.dbtype == 'movie':
            return 'movie'
        if self.dbtype == 'episode':
            return 'tv'
        return ''

    @property
    def infolabel_uniqueid_tmdb(self):
        return self.meta.get('UniqueID.tmdb')

    @property
    def infolabel_uniqueid_tvshow_tmdb(self):
        return self.meta.get('UniqueID.tvshow.tmdb')

    @cached_property
    def identifier_id(self):
        from tmdbhelper.lib.query.database.identifier import make_identifier_id
        return make_identifier_id(
            dbtype=f'{self.dbtype}s' if self.dbtype else None,
            query=self.query,
            season=self.season,
            episode=self.episode,
            imdb_id=self.imdb_id,
            year=self.year,
            episode_year=self.episode_year,
            infolabel_uniqueid_tmdb=self.infolabel_uniqueid_tmdb,
            infolabel_uniqueid_tvshow_tmdb=self.infolabel_uniqueid_tvshow_tmdb,
        )

    @cached_property
    def tmdb_id(self):
        identifier_details = self._parent.get_identifier_details(self.identifier_id)
        identifier_details = identifier_details or self._parent.set_identifier_details(
            self.identifier_id,
            self.get_tmdb_id(),
            self.tmdb_type
        )
        if identifier_details:
            # self.tmdb_type = identifier_details.tmdb_type  # TODO: Check if we need this in player like service
            return identifier_details.tmdb_id

    def get_tmdb_id_parent(self):
        if self.dbtype == 'episode':
            return self.infolabel_uniqueid_tvshow_tmdb or self._parent.get_tmdb_id_parent(
                tmdb_id=self.infolabel_uniqueid_tmdb,
                item_type='episode',
                season=self.season,
                episode=self.episode,
                imdb_id=self.imdb_id,
            )
        return self.infolabel_uniqueid_tmdb

    def get_tmdb_id(self):
        if self.dbtype in ('episode', 'movie'):
            return self.get_tmdb_id_parent() or self._parent.get_tmdb_id(
                tmdb_type=self.tmdb_type,
                query=self.query,
                imdb_id=self.imdb_id,
                year=self.year,
                episode_year=self.episode_year,
            )

    def get_ratings(self):
        if not self.details:
            return {}
        if not get_setting('use_online_ratings'):
            return {}
        if get_condvisibility("Skin.HasSetting(TMDbHelper.DisableRatings)"):
            return {}
        return self._parent.get_all_ratings(self.tmdb_type, self.tmdb_id, self.season, self.episode) or {}

    def get_artwork(self):
        if not self.details:
            return {}
        if not get_setting('use_online_artwork'):
            return {}
        if get_condvisibility("Skin.HasSetting(TMDbHelper.DisableArtwork)"):
            return {}
        return self.artwork


class PlayerMonitor(Player, CommonMonitorFunctions):
    def __init__(self):
        Player.__init__(self)
        CommonMonitorFunctions.__init__(self)
        self.property_prefix = 'Player'
        self.reset_properties()

    def onAVStarted(self):
        self.get_playingitem()

    def onAVChange(self):
        self.get_playingitem()

    def onPlayBackEnded(self):
        self.scrobbler_stop()
        self.reset_properties()

    def onPlayBackStopped(self):
        self.scrobbler_stop()
        self.reset_properties()

    def onPlayBackPaused(self):
        self.scrobbler_pause()

    def onPlayBackResumed(self):
        self.scrobbler_start()

    def onPlayBackSeek(self, *args, **kwargs):
        self.wait_for_seek()
        self.scrobbler_start()

    def onPlayBackSeekChapter(self, *args, **kwargs):
        self.wait_for_seek()
        self.scrobbler_start()

    def wait_for_seek(self, offset=1):
        monitor = Monitor()
        monitor.waitForAbort(offset)
        while (
            get_condvisibility("Player.Seeking")
            and not monitor.abortRequested()
        ):
            monitor.waitForAbort(1)
        del monitor

    def reset_player_item(self):
        self.player_item = PlayerItem(self)

    def reset_properties(self):
        self.clear_properties()
        self.clear_artwork()
        self.previous_item = None
        self.current_item = None
        self.playerstring = None
        self.scrobbler = None

    def scrobbler_start(self):
        if not self.scrobbler:
            return
        self.scrobbler_update()
        self.scrobbler.start(
            self.tmdb_type, self.tmdb_id,
            paused=get_condvisibility("Player.Paused"))

    def scrobbler_pause(self):
        if not self.scrobbler:
            return
        self.scrobbler_update()
        self.scrobbler.pause(self.tmdb_type, self.tmdb_id)

    def scrobbler_stop(self):
        if not self.scrobbler:
            return
        self.scrobbler_update()
        self.scrobbler.stop(self.tmdb_type, self.tmdb_id)

    def scrobbler_sync(self):
        if not self.scrobbler or not self.isPlayingVideo():
            return
        total_time = self.getTotalTime()
        if total_time <= 0:
            return
        if hasattr(self.scrobbler, 'update_total_time'):
            self.scrobbler.update_total_time(total_time)
        if not getattr(self.scrobbler, 'has_started', True):
            self.scrobbler_start()
            return
        if (self.getTime() / total_time) < 0.8:
            return
        self.scrobbler_update()
        self.scrobbler.sync(self.tmdb_type, self.tmdb_id)

    def scrobbler_update(self):
        if not self.scrobbler or not self.isPlayingVideo():
            return
        if self.previous_item and self.current_item and self.current_item != self.previous_item:
            return
        total_time = self.getTotalTime()
        if total_time and total_time > 0 and hasattr(self.scrobbler, 'update_total_time'):
            self.scrobbler.update_total_time(total_time)
        self.scrobbler.update_time(self.tmdb_type, self.tmdb_id, self.getTime())

    def get_scrobbler_item_meta(self):
        return {
            'tmdb_type': self.tmdb_type,
            'tmdb_id': self.tmdb_id,
            'season': self.season,
            'episode': self.episode,
            'imdb_id': self.imdb_id,
            'tvdb_id': self.tvdb_id,
        }

    @cached_property
    def player_item(self):
        return PlayerItem(self)

    @property
    def details(self):
        return self.player_item.details

    @property
    def artwork(self):
        return self.player_item.artwork

    @property
    def dbtype(self):
        return self.player_item.dbtype

    @property
    def dbid(self):
        return self.player_item.dbid

    @property
    def imdb_id(self):
        return self.player_item.imdb_id

    @property
    def tvdb_id(self):
        return self.player_item.tvdb_id

    @property
    def query(self):
        return self.player_item.query

    @property
    def year(self):
        return self.player_item.year

    @property
    def season(self):
        return self.player_item.season

    @property
    def episode(self):
        return self.player_item.episode

    @property
    def tmdb_type(self):
        return self.player_item.tmdb_type

    @property
    def tmdb_id(self):
        return self.player_item.tmdb_id

    def get_clearlogo(self):
        art = self.player_item.get_artwork()
        return (
            (
                art.get('clearlogo')
                or art.get('tvshow.clearlogo')
                or get_infolabel('Player.Art(clearlogo)')
                or get_infolabel('Player.Art(artist.clearlogo)')
                or get_infolabel('Player.Art(tvshow.clearlogo)')
            )
            if get_setting('service_prefers_online_clearlogo') else
            (
                get_infolabel('Player.Art(clearlogo)')
                or get_infolabel('Player.Art(artist.clearlogo)')
                or get_infolabel('Player.Art(tvshow.clearlogo)')
                or art.get('clearlogo')
                or art.get('tvshow.clearlogo')
            )

        )

    def update_crop(self):
        if get_condvisibility("!Skin.HasSetting(TMDbHelper.EnableCrop)"):
            return

        clearlogo = self.get_clearlogo()

        if clearlogo != self.previous_clearlogo:
            ImageFunctions(method='crop', is_thread=False, prefix='Player', artwork=clearlogo).run()
            self.previous_clearlogo = clearlogo

    def update_blur(self):
        if get_condvisibility("!Skin.HasSetting(TMDbHelper.EnableBlur)"):
            return

        art = self.player_item.get_artwork()

        fanart = (
            get_infolabel('Player.Art(fanart)')
            or get_infolabel('Player.Art(artist.fanart)')
            or get_infolabel('Player.Art(tvshow.fanart)')
            or art.get('fanart')
            or art.get('tvshow.fanart'))

        poster = (
            get_infolabel('Player.Art(poster)')
            or get_infolabel('Player.Art(artist.poster)')
            or get_infolabel('Player.Art(tvshow.poster)')
            or get_infolabel('Player.Icon')
            or art.get('poster')
            or art.get('tvshow.poster'))

        if poster != self.previous_poster:
            ImageFunctions(method='blur', is_thread=False, prefix='Player.Poster', artwork=poster).run()
            self.previous_poster = poster

        if fanart != self.previous_fanart:
            ImageFunctions(method='blur', is_thread=False, prefix='Player.Fanart', artwork=fanart).run()
            self.previous_fanart = fanart

    def update_artwork(self):
        self.update_crop()
        self.update_blur()

    def clear_artwork(self):
        self.clear_property('CropImage')
        self.clear_property('CropImage.Original')
        self.clear_property('Poster.BlurImage')
        self.clear_property('Poster.BlurImage.Original')
        self.clear_property('Fanart.BlurImage')
        self.clear_property('Fanart.BlurImage.Original')
        self.previous_clearlogo = None
        self.previous_poster = None
        self.previous_fanart = None

    def on_fullscreen(self):
        self.scrobbler_sync()

    def get_playingitem(self):
        # Check that video other than dummy splash video is playing
        if self.getPlayingFile() and self.getPlayingFile().endswith('dummy.mp4'):
            self.reset_properties()
            return

        # Get fresh info tags etc.
        self.reset_player_item()
        self.current_item = (
            self.dbtype,
            self.dbid,
            self.imdb_id,
            self.query,
            self.year,
            self.season,
            self.episode,
        )

        # Apply any pending resume / play-from-start offset even on same-item stream switches
        if self.dbtype in ('movie', 'episode', ):
            self._consume_pending_playback_offset()

        # Avoid resetting the same item
        if self.previous_item and self.current_item == self.previous_item:
            return

        # Stop previous scrobbler cleanly before clearing state
        self.scrobbler_stop()

        # Clear properties and store the last cleared item
        self.previous_item = self.current_item
        self.clear_properties()

        # Extra info only for Movies and Episodes. Exit early and only update monitor art for other types. TODO: Maybe get extra PVR info?
        if self.dbtype not in ('movie', 'episode', ):
            self.scrobbler = PlayerScrobblerFactory(total_time=self.getTotalTime())
            self.update_artwork()
            return

        # Launch intro/recap lookup & autoplay queueing IMMEDIATELY before synchronous
        # artwork crop/blur and ratings network calls so 0:00 recaps are never missed.
        self.queue_autoplay_episodes()
        self._apply_nightmode_if_active()

        # Initialize scrobbler with authoritative live VideoInfoTag metadata so UpNext
        # autoplay, stream switches, and startup races always scrobble the exact item.
        try:
            self.scrobbler = PlayerScrobblerFactory(
                total_time=self.getTotalTime(),
                item_meta=self.get_scrobbler_item_meta(),
            )
        except Exception:
            self.scrobbler = None

        # Update our artwork manipulation cropped logo
        try:
            self.update_artwork()
        except Exception:
            pass

        # Update ratings
        try:
            self.set_ratings_properties({'ratings': self.player_item.get_ratings()})
        except Exception:
            pass

        # Update our properties
        self.set_properties(self.details)
        if self.tmdb_id:
            self.set_property('playing.tmdb_id', self.tmdb_id)
        if self.season is not None:
            self.set_property('playing.season', self.season)
        if self.episode is not None:
            self.set_property('playing.episode', self.episode)
        if self.dbtype:
            self.set_property('playing.dbtype', self.dbtype)

        # Start the selected scrobblers after any resume seek.
        self.wait_for_seek(10)
        self.scrobbler_start()

    def _consume_pending_playback_offset(self):
        try:
            import json, time
            from xbmcgui import Window
            from tmdbhelper.lib.addon.thread import SafeThread

            win = Window(10000)
            raw = win.getProperty('xstream.pending_seek')
            if not raw:
                return
            data = json.loads(raw)
            ts = float(data.get('ts') or 0.0)
            if (time.time() - ts) > 90.0:
                win.clearProperty('xstream.pending_seek')
                return

            mode = str(data.get('mode') or '').strip().lower()
            target = float(data.get('target') or 0.0)
            if mode not in ('resume', 'start'):
                win.clearProperty('xstream.pending_seek')
                return

            # Guard against applying a stale seek to a different movie/episode
            pending_id = str(data.get('tmdb_id') or '').strip()
            if pending_id and self.tmdb_id and str(self.tmdb_id).strip() != pending_id:
                return
            if self.dbtype == 'episode':
                p_season = data.get('season')
                p_episode = data.get('episode')
                if p_season is not None and self.season is not None and int(p_season) != int(self.season):
                    return
                if p_episode is not None and self.episode is not None and int(p_episode) != int(self.episode):
                    return

            win.clearProperty('xstream.pending_seek')
            expected_file = self.getPlayingFile() if self.isPlayingVideo() else ''
            SafeThread(
                target=self._enforce_playback_offset_worker,
                args=(mode, target, expected_file),
            ).start()
        except Exception:
            pass

    def _enforce_playback_offset_worker(self, mode, target, expected_file=''):
        import time
        from xbmc import log as xbmc_log, LOGINFO
        mon = Monitor()
        try:
            deadline = time.monotonic() + 12.0
            while time.monotonic() < deadline and not mon.abortRequested():
                if self.isPlayingVideo():
                    if expected_file and self.getPlayingFile() and self.getPlayingFile() != expected_file:
                        return
                    if self.getTotalTime() > 0 or self.getTime() >= 0.5:
                        break
                if mon.waitForAbort(0.2):
                    return
            else:
                return

            if mode == 'resume' and target > 1.0:
                # Give Kodi a brief moment to apply any native StartOffset before seeking manually
                if mon.waitForAbort(0.4):
                    return
                if not self.isPlayingVideo():
                    return
                if expected_file and self.getPlayingFile() and self.getPlayingFile() != expected_file:
                    return
                total = self.getTotalTime()
                safe_target = min(target, total - 5.0) if total > 30.0 else target
                if safe_target <= 1.0:
                    return
                now = self.getTime()
                if now < safe_target - 5.0:
                    xbmc_log(f"[PlaybackOffset] Resuming from {now:.1f}s -> {safe_target:.1f}s (total={total:.1f}s)", LOGINFO)
                    self.seekTime(safe_target)
                    # Verify once after 1.2s in case HLS/inputstream.adaptive snapped back to 0 on initial keyframe
                    if not mon.waitForAbort(1.2) and self.isPlayingVideo():
                        if not expected_file or not self.getPlayingFile() or self.getPlayingFile() == expected_file:
                            after = self.getTime()
                            if after < safe_target - 10.0:
                                xbmc_log(f"[PlaybackOffset] Retry HLS resume seek {after:.1f}s -> {safe_target:.1f}s", LOGINFO)
                                self.seekTime(safe_target)
            elif mode == 'start':
                check_end = time.monotonic() + 3.0
                while time.monotonic() < check_end and not mon.abortRequested():
                    if not self.isPlayingVideo():
                        return
                    if expected_file and self.getPlayingFile() and self.getPlayingFile() != expected_file:
                        return
                    if self.getTime() > 15.0:
                        xbmc_log(f"[PlaybackOffset] Forcing play-from-start from {self.getTime():.1f}s -> 0.0s", LOGINFO)
                        self.seekTime(0.0)
                        return
                    if mon.waitForAbort(0.2):
                        return
        except Exception as exc:
            xbmc_log(f"[PlaybackOffset] Offset enforcement failed: {exc}", LOGINFO)

    def _apply_nightmode_if_active(self):
        try:
            from xbmcgui import Window
            from xbmc import executebuiltin
            if Window(10000).getProperty("NightMode_Active") == "true":
                for _ in range(10):
                    executebuiltin("Action(volampup)")
        except Exception:
            pass

    def queue_autoplay_episodes(self):
        if self.dbtype != 'episode':
            return
        if not self.tmdb_id or self.season is None or self.episode is None:
            return
        from tmdbhelper.lib.addon.thread import SafeThread
        SafeThread(
            target=self._queue_episodes_worker,
            args=(self.tmdb_id, self.season, self.episode, self.tvdb_id, self.imdb_id),
        ).start()

    def _queue_episodes_worker(self, tmdb_id, season, episode, tvdb_id=None, imdb_id=None):
        import threading
        from xbmc import PlayList, PLAYLIST_VIDEO, Monitor
        from tmdbhelper.lib.addon.thread import SafeThread
        playlist_ready = threading.Event()
        next_box = {}
        SafeThread(
            target=self._fetch_intro_segments,
            args=(tmdb_id, season, episode, playlist_ready, next_box, tvdb_id, imdb_id),
        ).start()
        m = Monitor()
        next_season = int(season)
        next_episode = int(episode) + 1
        has_next = True
        try:
            if not m.waitForAbort(1) and self.isPlayingVideo():
                playlist = PlayList(PLAYLIST_VIDEO)
                pos = playlist.getposition()
                remaining_in_playlist = (playlist.size() - 1 - pos) if (playlist.size() > 0 and pos >= 0) else 0
                from tmdbhelper.lib.player.action.episodes import PlayerNextEpisodes
                pne = PlayerNextEpisodes(
                    tmdb_id=tmdb_id,
                    season=season,
                    episode=episode,
                    player='xstream.json'
                )
                if playlist.size() == 1 and remaining_in_playlist <= 0:
                    pne.update(forced=True, single=False, clear=False)
                next_list = pne.next_episodes or []
                if next_list:
                    raw_next = next_list[0]
                    info = dict(raw_next.get('infolabels') or {})
                    art = dict(raw_next.get('art') or {})
                    try:
                        cfg_list = pne.configured_item or []
                        if cfg_list and cfg_list[0]:
                            info.update(getattr(cfg_list[0], 'infolabels', None) or {})
                            art.update(getattr(cfg_list[0], 'art', None) or {})
                    except Exception:
                        pass
                    parent_art = self.player_item.artwork or {}
                    for k in ('thumb', 'poster', 'fanart', 'landscape', 'clearlogo', 'clearart', 'banner'):
                        if not art.get(k) and parent_art.get(k):
                            art[k] = parent_art[k]
                        tvk = f'tvshow.{k}'
                        if not art.get(tvk) and (parent_art.get(tvk) or parent_art.get(k)):
                            art[tvk] = parent_art.get(tvk) or parent_art.get(k)
                    if not art.get('thumb'):
                        art['thumb'] = art.get('landscape') or art.get('fanart') or art.get('poster') or ''
                    if not art.get('tvshow.landscape'):
                        art['tvshow.landscape'] = art.get('thumb') or art.get('landscape') or art.get('tvshow.fanart') or ''
                    next_season = int(info.get('season') or season)
                    next_episode = int(info.get('episode') or (int(episode) + 1))
                    showtitle = info.get('tvshowtitle') or self.query or ''
                    ep_title = info.get('title') or f"Episode {next_episode}"
                    try:
                        rating_val = float(info.get('rating') or 0.0)
                    except (TypeError, ValueError):
                        rating_val = 0.0
                    try:
                        runtime_val = int(info.get('duration') or 0)
                    except (TypeError, ValueError):
                        runtime_val = 0
                    next_box['next_episode'] = {
                        'episodeid': f"{tmdb_id}.{next_season}.{next_episode}",
                        'tvshowid': str(tmdb_id),
                        'title': ep_title,
                        'showtitle': showtitle,
                        'season': next_season,
                        'episode': next_episode,
                        'plot': info.get('plot') or '',
                        'rating': rating_val,
                        'firstaired': info.get('premiered') or info.get('aired') or '',
                        'playcount': int(info.get('playcount') or 0),
                        'runtime': runtime_val,
                        'art': art,
                    }
                    next_box['play_url'] = f"plugin://script.module.xstreamscraper/?id={tmdb_id}&season={next_season}&episode={next_episode}"
                else:
                    has_next = False
        except Exception:
            pass
        finally:
            playlist_ready.set()

        if m.abortRequested() or not self.isPlayingVideo() or not has_next:
            return

        # Trigger preloading for next episode (including season transition S+1 E1) in background
        m.waitForAbort(8)
        if m.abortRequested() or not self.isPlayingVideo():
            return
        try:
            from xbmc import executebuiltin
            executebuiltin(f"RunPlugin(plugin://script.module.xstreamscraper/?id={tmdb_id}&season={next_season}&episode={next_episode}&preload=true)")
        except Exception:
            pass

    @staticmethod
    def _parse_introdb_response(data, total_time=0):
        skip_segments = []
        raw_counts = {'recap': 0, 'intro': 0}
        notification_offset = None
        if not isinstance(data, dict):
            return skip_segments, notification_offset, raw_counts

        for seg_kind in ('recap', 'intro'):
            raw_list = data.get(seg_kind) or []
            raw_counts[seg_kind] = len(raw_list) if isinstance(raw_list, list) else 0
            candidates = []
            for seg in raw_list:
                if not isinstance(seg, dict):
                    continue
                end_ms = seg.get('end_ms')
                if end_ms is None:
                    continue
                start_ms = seg.get('start_ms')
                if start_ms is None:
                    start_ms = 0
                try:
                    start_sec = float(start_ms) / 1000.0
                    end_sec = float(end_ms) / 1000.0
                except (TypeError, ValueError):
                    continue
                if start_sec < 0.0 or end_sec <= start_sec or (end_sec - start_sec) < 3.0:
                    continue
                if total_time > 0 and end_sec >= (total_time - 2.0):
                    continue
                try:
                    conf = float(seg.get('confidence')) if seg.get('confidence') is not None else 0.5
                except (TypeError, ValueError):
                    conf = 0.5
                try:
                    sub_count = int(seg.get('submission_count') or 1)
                except (TypeError, ValueError):
                    sub_count = 1
                score = conf + (sub_count * 0.001)
                candidates.append((score, start_sec, end_sec))

            candidates.sort(key=lambda item: (-item[0], item[1]))
            accepted = []
            for _score, start_sec, end_sec in candidates:
                if any(not (end_sec <= acc_start or start_sec >= acc_end) for acc_start, acc_end in accepted):
                    continue
                accepted.append((start_sec, end_sec))
                skip_segments.append({'kind': seg_kind, 'start': start_sec, 'end': end_sec})

        skip_segments.sort(key=lambda item: item['start'])

        for seg in (data.get('credits') or []):
            if not isinstance(seg, dict):
                continue
            start_ms = seg.get('start_ms')
            if start_ms is not None:
                try:
                    credits_ms = float(start_ms)
                except (TypeError, ValueError):
                    continue
                if credits_ms > 60000:
                    credits_start = credits_ms / 1000.0
                    if total_time > 0 and (total_time * 0.70) <= credits_start < (total_time - 30.0):
                        notification_offset = int(credits_start)
                    break

        return skip_segments, notification_offset, raw_counts

    def _fetch_intro_segments(self, tmdb_id, season, episode, playlist_ready=None, next_box=None, tvdb_id=None, imdb_id=None):
        import urllib.request, urllib.error, json, base64, uuid
        from xbmc import executeJSONRPC, log as xbmc_log, LOGINFO

        session_id = uuid.uuid4().hex[:8]
        payload = {
            'session_id': session_id,
            'current_episode': {
                'episodeid': f"{tmdb_id}.{season}.{episode}",
                'tvshowid': str(tmdb_id),
                'season': int(season),
                'episode': int(episode),
            },
        }

        def _notify_upnext(data_obj):
            try:
                b64 = base64.b64encode(json.dumps(data_obj).encode('utf-8')).decode('ascii')
                rpc = {
                    'jsonrpc': '2.0',
                    'method': 'JSONRPC.NotifyAll',
                    'params': {
                        'sender': 'plugin.video.themoviedb.helper.SIGNAL',
                        'message': 'Other.upnext_data',
                        'data': [b64],
                    },
                    'id': 1,
                }
                executeJSONRPC(json.dumps(rpc))
                xbmc_log(f"[IntroSkip] Sent upnext_data for tmdb={tmdb_id} S{season}E{episode}: {data_obj}", LOGINFO)
                return True
            except Exception as exc:
                xbmc_log(f"[IntroSkip] NotifyAll failed for tmdb={tmdb_id} S{season}E{episode}: {exc}", LOGINFO)
                return False

        def _valid_int_id(val):
            try:
                return int(str(val).strip()) > 0
            except (TypeError, ValueError):
                return False

        try:
            # Brief non-blocking wait (max 1.0s) so duration_ms can be included without delaying 0:00 recaps
            mon = Monitor()
            total_time = self.getTotalTime() if self.isPlayingVideo() else 0
            waited = 0
            while total_time <= 0 and self.isPlayingVideo() and waited < 5 and not mon.abortRequested():
                if mon.waitForAbort(0.2):
                    break
                waited += 1
                total_time = self.getTotalTime() if self.isPlayingVideo() else 0

            duration_ms = int(total_time * 1000) if total_time > 0 else 0
            dur_q = f"&duration_ms={duration_ms}" if duration_ms > 0 else ""

            tvdb_raw = str(tvdb_id if tvdb_id is not None else (getattr(self, 'tvdb_id', None) or '')).strip()
            imdb_raw = str(imdb_id if imdb_id is not None else (getattr(self, 'imdb_id', None) or '')).strip()

            # Check already-cached player_item details (no blocking network call) for tvdb/imdb if missing
            if (not tvdb_raw or not imdb_raw.startswith('tt')) and hasattr(self, 'player_item'):
                cached_base = getattr(self.player_item, '__dict__', {}).get('baseitem') or {}
                cached_ids = (cached_base.get('listitem') or {}).get('unique_ids') or {}
                if not tvdb_raw and cached_ids.get('tvdb'):
                    tvdb_raw = str(cached_ids.get('tvdb')).strip()
                if not imdb_raw.startswith('tt') and cached_ids.get('imdb'):
                    imdb_raw = str(cached_ids.get('imdb')).strip()

            base_q = f"season={int(season)}&episode={int(episode)}&details=true"
            # Build ordered candidates: (source_id_kind, source_id_val, has_duration, url)
            # Priority 1: TMDB — TMDbHelper's season/episode numbers are in TMDB order, and TheIntroDB v4
            # translates TMDB coordinates to its TVDB storage record natively (~150ms).
            # Priority 2: TVDB fallback (if TMDB fails or maps to a different record).
            # Priority 3: IMDb fallback.
            queries = []
            if _valid_int_id(tmdb_id):
                if dur_q:
                    queries.append(('tmdb', str(tmdb_id).strip(), True, f"https://api.theintrodb.org/v4/media?tmdb_id={tmdb_id}&{base_q}{dur_q}"))
                queries.append(('tmdb', str(tmdb_id).strip(), False, f"https://api.theintrodb.org/v4/media?tmdb_id={tmdb_id}&{base_q}"))
            if _valid_int_id(tvdb_raw):
                if dur_q and not _valid_int_id(tmdb_id):
                    queries.append(('tvdb', tvdb_raw, True, f"https://api.theintrodb.org/v4/media?tvdb_id={tvdb_raw}&{base_q}{dur_q}"))
                queries.append(('tvdb', tvdb_raw, False, f"https://api.theintrodb.org/v4/media?tvdb_id={tvdb_raw}&{base_q}"))
            if imdb_raw.startswith('tt'):
                queries.append(('imdb', imdb_raw, False, f"https://api.theintrodb.org/v4/media?imdb_id={imdb_raw}&{base_q}"))

            segments_by_kind = {'recap': [], 'intro': []}
            best_offset = None
            last_counts = {'recap': 0, 'intro': 0}
            resolved_base_tvdb_ids = set()

            for id_kind, id_val, has_dur, req_url in queries:
                if segments_by_kind['recap'] and segments_by_kind['intro']:
                    break
                # Avoid a redundant un-filtered TVDB request when TMDB already returned the exact same TVDB record
                if id_kind == 'tvdb' and not has_dur and id_val in resolved_base_tvdb_ids:
                    continue

                req = urllib.request.Request(
                    req_url,
                    headers={'User-Agent': 'Kodi-TMDbHelper/6.0', 'Accept': 'application/json'},
                )
                try:
                    with urllib.request.urlopen(req, timeout=8.0) as resp:
                        data = json.loads(resp.read().decode('utf-8'))
                except urllib.error.HTTPError as http_err:
                    xbmc_log(f"[IntroSkip] HTTP {http_err.code} for {req_url}", LOGINFO)
                    continue
                except Exception as req_err:
                    xbmc_log(f"[IntroSkip] Request error for {req_url}: {req_err}", LOGINFO)
                    continue

                if not isinstance(data, dict):
                    continue

                if not has_dur and data.get('tvdb_id'):
                    resolved_base_tvdb_ids.add(str(data.get('tvdb_id')).strip())

                # Refresh total_time in case duration became available during HTTP fetch
                if total_time <= 0 and self.isPlayingVideo():
                    total_time = self.getTotalTime()

                segs, offset, counts = self._parse_introdb_response(data, total_time=total_time)
                last_counts = counts
                if offset is not None and best_offset is None:
                    best_offset = offset

                added_any = False
                for kind in ('recap', 'intro'):
                    if not segments_by_kind[kind]:
                        kind_segs = [s for s in segs if s.get('kind') == kind]
                        if kind_segs:
                            segments_by_kind[kind] = kind_segs
                            added_any = True

                if added_any:
                    xbmc_log(
                        f"[IntroSkip] Matched {req_url} (raw recap={counts['recap']}, intro={counts['intro']}) -> {segs}",
                        LOGINFO,
                    )
                else:
                    xbmc_log(
                        f"[IntroSkip] No new usable segments from {req_url} (raw recap={counts['recap']}, intro={counts['intro']}, raw_recap={data.get('recap')})",
                        LOGINFO,
                    )

                if segments_by_kind['recap'] and segments_by_kind['intro']:
                    break
                # Once a base (non-duration) query succeeded with segments and we don't have a differing TVDB id to try, stop early
                if not has_dur and (segments_by_kind['recap'] or segments_by_kind['intro']) and (
                    not _valid_int_id(tvdb_raw) or tvdb_raw in resolved_base_tvdb_ids
                ):
                    break

            best_segments = sorted(
                segments_by_kind['recap'] + segments_by_kind['intro'],
                key=lambda item: item['start'],
            )

            if best_segments:
                payload['skip_segments'] = best_segments
            else:
                xbmc_log(
                    f"[IntroSkip] No skip_segments found for tmdb={tmdb_id} tvdb={tvdb_raw} imdb={imdb_raw} S{season}E{episode} (raw={last_counts})",
                    LOGINFO,
                )
            if best_offset is not None:
                payload['notification_offset'] = best_offset
        except Exception as e:
            xbmc_log(f"[IntroSkip] Lookup failed for tmdb={tmdb_id} S{season}E{episode}: {e}", LOGINFO)

        sent_initial = False
        if payload.get('skip_segments') and playlist_ready is not None and not playlist_ready.is_set():
            sent_initial = _notify_upnext(dict(payload))

        if playlist_ready is not None:
            playlist_ready.wait(timeout=6.0)

        if isinstance(next_box, dict):
            if next_box.get('next_episode'):
                payload['next_episode'] = next_box['next_episode']
            if next_box.get('play_url'):
                payload['play_url'] = next_box['play_url']

        if not payload.get('next_episode') and not payload.get('skip_segments') and not payload.get('notification_offset'):
            return

        if sent_initial and not payload.get('next_episode') and not payload.get('play_url'):
            return

        _notify_upnext(payload)
