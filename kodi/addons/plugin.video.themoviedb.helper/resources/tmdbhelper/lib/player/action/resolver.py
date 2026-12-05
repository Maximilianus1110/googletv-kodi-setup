from jurialmunkey.ftools import cached_property
from tmdbhelper.lib.addon.plugin import executebuiltin, format_folderpath
from tmdbhelper.lib.addon.logger import kodi_log


PLAYER_ACTION_TYPE_NONE = 0
PLAYER_ACTION_TYPE_LIST = 1
PLAYER_ACTION_TYPE_FSTR = 2


class PlayerResolverBase:

    """
    Kodi does 5x retries to resolve url if isPlayable property is set - strm files force this property.
    However, external plugins might not resolve directly to URL and instead might require PlayMedia.
    Also, if external plugin endpoint is a folder we need to do ActivateWindow/Container.Update instead.
    Passing False to setResolvedUrl doesn't work correctly and the retry is triggered anyway.
    In these instances we use a hack to avoid the retry by first resolving to a dummy file instead.
    """

    def __init__(self, player, handle=None):
        self.player = player
        self.handle = handle

    allow_playlist = True

    def update_playerstring(self):
        from tmdbhelper.lib.player.action.playerstring import load_playerstring
        kodi_log(['lib.player - playerstring:\n', f'{load_playerstring(self.listitem)}'], 1)

    @cached_property
    def playlist(self):
        return self.get_playlist() or self.get_strm_playlist()

    def get_strm_playlist(self):
        if not self.is_strm_file:
            return
        from xbmc import PlayList, PLAYLIST_VIDEO
        # Workaround: Kodi expands STRM entries and their properties before playback
        # when started through its playlist player, but not after plugin resolution.
        # WARNING: This clears the existing video queue, even with allow_playlist=False,
        # breaking playlist continuation (including queued next episodes).
        # TODO: An upstream Kodi fix is needed to expand resolved STRM files within
        # the current playlist without this dummy-resolution and playlist workaround.
        playlist = PlayList(PLAYLIST_VIDEO)
        playlist.clear()
        playlist.add(self.path, self.listitem)
        return playlist

    def get_playlist(self):

        if not self.allow_playlist:
            kodi_log(f'lib.player - Playlist: Skipping', 1)
            return

        if not self.player.make_playlist:
            kodi_log(f'lib.player - Playlist: Disabled', 1)
            return

        if not self.next_episodes.listitem:
            kodi_log(f'lib.player - Playlist: No Items', 1)
            return

        kodi_log(f'lib.player - Playlist: Updating', 1)
        return self.next_episodes.update(listitem=self.listitem)

    """
    setResolvedUrl
    """

    def execute_seturl(self):
        from xbmcplugin import setResolvedUrl
        kodi_log(['lib.player - resolving path to url\n', self.path, f'\nPlaylist {bool(self.playlist)}'], 1)  # Print self.playlist to log to make sure property initialises
        self.update_playerstring()
        setResolvedUrl(self.handle, True, self.listitem)

    """
    Player
    """

    def execute_player(self):
        from xbmc import Player
        kodi_log(['lib.player - playing path with xbmc.Player():\n', self.action, f'\nPlaylist {bool(self.playlist)}'], 1)
        self.update_playerstring()
        Player().play(self.playlist) if self.playlist else Player().play(self.action, self.listitem)

    """
    Action
    """

    def execute_action(self):
        kodi_log(['lib.player - executing action:\n', self.action], 1)
        executebuiltin(self.action)

    """
    Dummy Resolver
    """

    @cached_property
    def dummy(self):
        from tmdbhelper.lib.player.action.dummy import PlayerDummy
        return PlayerDummy(self)

    @cached_property
    def is_resolvable(self):
        if self.dummy.success:
            return False
        if not self.dummy.is_handle:
            return False
        if self.dummy.is_action:
            return False
        return True

    """
    Execute
    """

    @cached_property
    def success(self):
        return self.execute()

    def execute(self):

        # Force close any busy dialogs to avoid duplicate busy error which causes app exit
        executebuiltin('Dialog.Close(busydialog, force)')

        if not self.path:
            return False

        if not self.listitem:
            return False

        if self.is_resolvable:
            self.execute_seturl()
            return True

        if not self.action:
            return False

        if self.is_folder:
            self.execute_action()
            return True

        self.execute_player()
        return True


class PlayerResolverNone(PlayerResolverBase):
    action_type = PLAYER_ACTION_TYPE_NONE
    path_folder = None
    is_resolved = False

    @cached_property
    def is_strm(self):
        if self.player.is_strm:
            return True
        return self.is_strm_file

    @cached_property
    def is_strm_file(self):
        return self.path.lower().endswith('.strm') and not self.is_folder

    @cached_property
    def is_folder(self):
        if not self.path:
            return
        if self.path.startswith('executebuiltin://'):
            return True
        if self.path_folder is not None:
            return self.path_folder
        return self.player.is_folder

    @cached_property
    def action(self):
        if not self.path:
            return
        if self.path.startswith('executebuiltin://'):
            return self.path.replace('executebuiltin://', '')
        if self.is_folder:
            return format_folderpath(self.path)
        if self.is_strm_file:
            # Resolving to a STRM bypasses Kodi's playlist expansion.
            return self.path
        if not self.player.is_resolvable:
            return self.path
        if self.handle is None:
            return self.path

    @staticmethod
    def _lookup_kodi_resume_bookmark(full_url='', tmdb_type='', tmdb_id=None, season=None, episode=None):
        """Read Kodi's local MyVideos*.db resume bookmark (type=1) in read-only mode."""
        try:
            import os, re, sqlite3
            from urllib.parse import parse_qsl
            import xbmcvfs
            db_dir = xbmcvfs.translatePath('special://database/')
            if not db_dir or not os.path.isdir(db_dir):
                return 0.0, 0.0
            candidates = []
            for fname in os.listdir(db_dir):
                m = re.match(r'^MyVideos(\d+)\.db$', fname, flags=re.IGNORECASE)
                if m:
                    candidates.append((int(m.group(1)), os.path.join(db_dir, fname)))
            if not candidates:
                return 0.0, 0.0
            candidates.sort(key=lambda item: item[0], reverse=True)
            db_path = candidates[0][1]
        except Exception:
            return 0.0, 0.0

        conn = None
        try:
            conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=0.5)
            cur = conn.cursor()
            cur.execute(
                "SELECT p.strPath, f.strFilename, b.timeInSeconds, b.totalTimeInSeconds "
                "FROM bookmark b "
                "JOIN files f ON f.idFile = b.idFile "
                "JOIN path p ON p.idPath = f.idPath "
                "WHERE b.type = 1 AND b.timeInSeconds > 0 "
                "AND (p.strPath LIKE 'plugin://plugin.video.themoviedb.helper%' "
                "     OR p.strPath LIKE 'plugin://script.module.xstreamscraper%') "
                "ORDER BY b.idBookmark DESC LIMIT 200"
            )
            rows = cur.fetchall()
            target_id = str(tmdb_id).strip() if tmdb_id is not None else ''
            is_ep = season is not None and episode is not None and str(season).strip() != '' and str(episode).strip() != ''
            fallback_match = None

            for str_path, str_filename, t_sec, tot_sec in rows:
                p_str = str_path or ''
                f_str = str_filename or ''
                combined = p_str + f_str
                try:
                    t_val = float(t_sec or 0.0)
                    tot_val = float(tot_sec or 0.0)
                except (TypeError, ValueError):
                    continue
                if t_val <= 0.0:
                    continue
                if full_url and combined == full_url:
                    return t_val, tot_val
                if fallback_match is None and target_id:
                    q = f_str.split('?', 1)[1] if '?' in f_str else ''
                    if not q:
                        continue
                    params = dict(parse_qsl(q, keep_blank_values=True))
                    row_id = str(params.get('tmdb_id') or params.get('id') or '').strip()
                    if row_id != target_id:
                        continue
                    row_s = str(params.get('season') or '').strip()
                    row_e = str(params.get('episode') or '').strip()
                    if is_ep:
                        if row_s == str(int(season)) and row_e == str(int(episode)):
                            fallback_match = (t_val, tot_val)
                    else:
                        row_type = str(params.get('tmdb_type') or '').strip().lower()
                        if not row_s and not row_e and row_type in ('', 'movie'):
                            fallback_match = (t_val, tot_val)

            if fallback_match:
                return fallback_match
        except Exception:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        return 0.0, 0.0

    @cached_property
    def listitem(self):
        import json, sys, time
        from xbmc import getInfoLabel
        from xbmcgui import Window

        is_resume = any(str(a).lower() == 'resume:true' for a in sys.argv[1:])
        is_from_start = any(str(a).lower() == 'resume:false' for a in sys.argv[1:])

        item_tmdb_id = getattr(self.player.item, 'tmdb_id', None)
        item_tmdb_type = getattr(self.player.item, 'tmdb_type', None) or ''
        item_season = getattr(self.player.item, 'season', None)
        item_episode = getattr(self.player.item, 'episode', None)

        def _to_float(val):
            try:
                return float(val) if val not in (None, '') else 0.0
            except (TypeError, ValueError):
                return 0.0

        prop_resume = _to_float(self.player.item.details.infoproperties.get('ResumeTime'))
        prop_total = _to_float(self.player.item.details.infoproperties.get('TotalTime'))

        full_url = ''
        if len(sys.argv) >= 3 and str(sys.argv[0]).startswith('plugin://'):
            full_url = f'{sys.argv[0]}{sys.argv[2]}'
        elif len(sys.argv) >= 1 and str(sys.argv[0]).startswith('plugin://'):
            full_url = str(sys.argv[0])

        db_resume, db_total = self._lookup_kodi_resume_bookmark(
            full_url=full_url,
            tmdb_type=item_tmdb_type,
            tmdb_id=item_tmdb_id,
            season=item_season,
            episode=item_episode,
        )

        # Prefer Kodi's exact local bookmark (matches the MM:SS shown in the Resume dialog),
        # falling back to TMDbHelper's Trakt-synced ResumeTime and ListItem GUI property.
        resume_time = db_resume if db_resume > 0 else prop_resume
        total_time = db_total if db_total > 0 else prop_total
        if is_resume and resume_time <= 0:
            gui_resume = _to_float(getInfoLabel('ListItem.Property(ResumeTime)'))
            gui_total = _to_float(getInfoLabel('ListItem.Property(TotalTime)'))
            if gui_resume > 0:
                resume_time = gui_resume
            if total_time <= 0 and gui_total > 0:
                total_time = gui_total

        win = Window(10000)
        pending_identity = {
            'tmdb_type': 'episode' if (item_season is not None and item_episode is not None) else 'movie',
            'tmdb_id': str(item_tmdb_id) if item_tmdb_id is not None else '',
            'season': int(item_season) if item_season not in (None, '') else None,
            'episode': int(item_episode) if item_episode not in (None, '') else None,
        }

        if is_resume:
            win.clearProperty('xstream.play_from_start')
            if resume_time > 0:
                safe_total = total_time if total_time > resume_time else max(resume_time + 600.0, 3600.0)
                now_ts = time.time()
                win.setProperty('xstream.target_resume', f'{resume_time}|{safe_total}|{now_ts}')
                win.setProperty('xstream.pending_seek', json.dumps({
                    **pending_identity,
                    'mode': 'resume',
                    'target': resume_time,
                    'total': safe_total,
                    'ts': now_ts,
                }))
                # Ensure infotagger sets a complete CBookmark (time + total > 0 so CBookmark::IsSet() is True)
                self.player.item.details.infoproperties['ResumeTime'] = int(resume_time)
                self.player.item.details.infoproperties['TotalTime'] = int(safe_total)
            else:
                win.clearProperty('xstream.target_resume')
                win.clearProperty('xstream.pending_seek')
        else:
            win.clearProperty('xstream.target_resume')
            if is_from_start or resume_time > 0:
                now_ts = time.time()
                win.setProperty('xstream.play_from_start', str(now_ts))
                win.setProperty('xstream.pending_seek', json.dumps({
                    **pending_identity,
                    'mode': 'start',
                    'target': 0.0,
                    'total': 0.0,
                    'ts': now_ts,
                }))
            else:
                win.clearProperty('xstream.play_from_start')
                win.clearProperty('xstream.pending_seek')
            self.player.item.details.infoproperties.pop('ResumeTime', None)
            self.player.item.details.infoproperties.pop('TotalTime', None)
            self.player.item.details.infoproperties.pop('StartOffset', None)
            self.player.item.details.infoproperties.pop('StartPercent', None)
            self.player.item.details.infolabels.pop('resumetime', None)

        self.player.item.details.params = {}
        self.player.item.details.path = self.path
        self.player.item.details.infoproperties['isPlayable'] = 'false' if self.is_folder else 'true'
        self.player.item.details.infoproperties['is_folder'] = 'true' if self.is_folder else 'false'
        li = self.player.item.details.get_listitem()
        if not is_resume:
            try:
                li.getVideoInfoTag().setResumePoint(0.0, 0.0)
                li.setProperty('StartOffset', '0')
                li.setProperty('ResumeTime', '0')
            except Exception:
                pass
        return li

    @cached_property
    def next_episodes(self):
        from tmdbhelper.lib.player.action.episodes import PlayerNextEpisodes
        return PlayerNextEpisodes(
            tmdb_id=self.player.item.tmdb_id,
            season=self.player.item.season,
            episode=self.player.item.episode,
            player=self.player.file
        )


class PlayerResolverList(PlayerResolverNone):
    action_type = PLAYER_ACTION_TYPE_LIST

    @cached_property
    def path_finder(self):
        from tmdbhelper.lib.player.action.pathfinder import PathFinder
        return PathFinder(self.player.item.string_format_map, self.player.actions)

    @cached_property
    def path(self):
        try:
            return self.path_finder.path_tuple[0]
        except (AttributeError, IndexError, TypeError):
            return

    @cached_property
    def path_folder(self):
        try:
            return self.path_finder.path_tuple[1]
        except (AttributeError, IndexError, TypeError):
            return


class PlayerResolverFStr(PlayerResolverNone):
    action_type = PLAYER_ACTION_TYPE_FSTR

    @cached_property
    def path(self):
        if self.player.is_local:
            return self.player.actions
        return self.player.item.string_format_map(self.player.actions)


def PlayerResolver(player, handle=None):
    if isinstance(player.actions, list):
        return PlayerResolverList(player, handle=handle)
    if isinstance(player.actions, str):
        return PlayerResolverFStr(player, handle=handle)
