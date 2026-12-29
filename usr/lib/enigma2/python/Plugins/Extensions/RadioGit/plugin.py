#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
#########################################################
#                                                       #
#  RadioGit Plugin                                      #
#  Created by Lululla (https://github.com/Belfagor2005) #
#  License: CC BY-NC-SA 4.0                             #
#  https://creativecommons.org/licenses/by-nc-sa/4.0    #
#                                                       #
#  Features:                                            #
#    - Browse M3U radio playlists stored on GitHub      #
#    - Play stations, next/previous with CH+/CH-        #
#    - Search inside any folder or playlist             #
#    - Export a playlist to a favourites bouquet        #
#    - Hybrid skin: HD / FHD / WQHD / UHD               #
#    - Non-blocking network I/O                         #
#                                                       #
#  Credits:                                             #
#    - Original concept by Lululla                      #
#    - Playlists by junguler (m3u-radio-music-playlists)#
#                                                       #
#  Usage of this code without proper attribution        #
#  is strictly prohibited.                              #
#  For modifications and redistribution,                #
#  please maintain this credit header.                  #
#########################################################
"""
from __future__ import absolute_import, print_function

import hashlib
import io
import json
import ssl
from glob import glob
from os import makedirs, remove
from os.path import exists, getsize, join
from re import compile as re_compile, sub

from six.moves.urllib.error import HTTPError
from six.moves.urllib.parse import quote
from six.moves.urllib.request import Request, urlopen
from twisted.internet.threads import deferToThread

from enigma import (
    RT_HALIGN_LEFT,
    RT_VALIGN_CENTER,
    eListboxPythonMultiContent,
    ePicLoad,
    eServiceReference,
    eTimer,
    gFont,
    iServiceInformation,
    loadPNG,
)

try:
    from Components.AVSwitch import AVSwitch
except ImportError:
    from Components.AVSwitch import eAVControl as AVSwitch
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.MultiContent import MultiContentEntryText
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Components.ServiceEventTracker import InfoBarBase

try:
    from Components.MultiContent import (
        MultiContentEntryPixmapAlphaBlend as MultiContentEntryPixmap,
    )
except ImportError:
    from Components.MultiContent import (
        MultiContentEntryPixmapAlphaTest as MultiContentEntryPixmap,
    )

from Screens.InfoBarGenerics import (
    InfoBarAudioSelection,
    InfoBarMenu,
    InfoBarNotifications,
    InfoBarSeek,
    InfoBarSubtitleSupport,
)
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.Directories import SCOPE_PLUGINS, resolveFilename

from . import _, __version__
from . import Utils
from .lib.skin_scaler import get_scaler
from .updater import UpdateNotifier

__author__ = "Lululla"

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------
PLUGIN_PATH = resolveFilename(SCOPE_PLUGINS, "Extensions/RadioGit")
SKIN_PATH = join(PLUGIN_PATH, "skin")
TEMPLATES = join(SKIN_PATH, "templates")
CACHE_DIR = "/tmp/radiogit"

TITLE_PLUG = "Radio Git"
DESC_PLUGIN = "Browse and play M3U radio playlists stored on GitHub"

# GitHub repository with the playlists. The git "trees" API is used to list
# folders because, unlike the "contents" API, it is not capped at 1000
# entries (some folders of this repository hold more than 5000 playlists).
REPO = "junguler/m3u-radio-music-playlists"
BRANCH = "main"
TREE_URL = "https://api.github.com/repos/%s/git/trees/%s"
RAW_URL = "https://raw.githubusercontent.com/%s/%s/%s"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)
TIMEOUT = 20
MAX_PLAYLIST_BYTES = 8 * 1024 * 1024
SERVICE_TYPE = "4097"

KIND_FOLDER = "folder"
KIND_PLAYLIST = "playlist"
KIND_STATION = "station"

scaler = get_scaler()
aspect_manager = Utils.AspectManager()


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def load_skin(template):
    """Return the hybrid template scaled to the current framebuffer."""
    return scaler.load(join(TEMPLATES, template), SKIN_PATH)


def image(name):
    """Resolution specific bitmap: images/<name>_<hd|fhd|wqhd|uhd>.png"""
    return join(SKIN_PATH, "images", "%s_%s.png" % (name, scaler.tag))


def make_timer(callback):
    """eTimer that works on both OE-A (timeout.connect) and DreamOS."""
    timer = eTimer()
    try:
        timer._conn = timer.timeout.connect(callback)
    except AttributeError:
        timer.callback.append(callback)
    return timer


def ensure_cache():
    if not exists(CACHE_DIR):
        try:
            makedirs(CACHE_DIR)
        except OSError as e:
            print("[RadioGit] cannot create cache dir:", e)


def clear_cache():
    """Delete only files created by this plugin."""
    for f in glob(join(CACHE_DIR, "*")):
        try:
            remove(f)
        except OSError:
            pass


def to_text(data):
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data


def service_ref(url, name):
    ref = "%s:0:1:0:0:0:0:0:0:0:%s:%s" % (
        SERVICE_TYPE, url.replace(":", "%3a"), name.replace(":", "%3a"))
    sref = eServiceReference(ref)
    sref.setName(name)
    return sref


class NetworkError(Exception):
    pass


# ---------------------------------------------------------------------------
# network (blocking: call through deferToThread)
# ---------------------------------------------------------------------------
def http_get(url, accept="*/*", limit=None):
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        resp = urlopen(req, timeout=TIMEOUT)
    except HTTPError as e:
        if e.code in (403, 429) and \
                e.headers.get("X-RateLimit-Remaining") == "0":
            raise NetworkError(
                _("GitHub request limit reached, try again in an hour"))
        raise NetworkError(_("Server error %s") % e.code)
    except ssl.SSLError:
        # old images with outdated certificates
        ctx = ssl._create_unverified_context()
        resp = urlopen(req, timeout=TIMEOUT, context=ctx)
    except Exception as e:
        raise NetworkError(_("Network error: %s") % e)
    try:
        return resp.read(limit) if limit else resp.read()
    finally:
        resp.close()


def list_folder(tree, path):
    """Folders and .m3u files of one repository folder, folders first."""
    data = json.loads(to_text(http_get(
        TREE_URL % (REPO, tree), "application/vnd.github+json")))
    items = []
    for entry in data.get("tree", []):
        name = entry.get("path", "")
        full = (path + "/" + name) if path else name
        if entry.get("type") == "tree" and not name.startswith("."):
            items.append({"name": name, "kind": KIND_FOLDER,
                          "sha": entry.get("sha"), "path": full})
        elif entry.get("type") == "blob" and name.lower().endswith(".m3u"):
            items.append({"name": name[:-4], "kind": KIND_PLAYLIST,
                          "path": full,
                          "url": RAW_URL % (REPO, BRANCH,
                                            quote(full.encode("utf-8")))})
    items.sort(key=lambda i: (i["kind"] != KIND_FOLDER, i["name"].lower()))
    return items


_ATTR_RE = re_compile(r'([\w-]+)="([^"]*)"')


def _split_extinf(line):
    """'#EXTINF:-1 a="x,y",Name' -> ('-1 a="x,y"', 'Name')."""
    body = line[8:]
    quoted = False
    for i, ch in enumerate(body):
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            return body[:i], body[i + 1:]
    return body, ""


def parse_m3u(text):
    """Return a list of stations {name, url, logo, group}."""
    stations = []
    info = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("#EXTINF"):
            attrs, name = _split_extinf(line)
            values = dict(_ATTR_RE.findall(attrs))
            info = {
                "name": Utils.html_unescape(name.strip()),
                "logo": values.get("tvg-logo") or values.get("tv-logo") or
                values.get("logo") or "",
                "group": values.get("group-title", ""),
            }
        elif line.startswith("#"):
            continue
        elif "://" in line:
            station = info or {"name": "", "logo": "", "group": ""}
            station["url"] = line
            if not station["name"]:
                station["name"] = line
            station["kind"] = KIND_STATION
            stations.append(station)
            info = None
    return stations


def load_playlist(url):
    data = http_get(url, limit=MAX_PLAYLIST_BYTES)
    return parse_m3u(to_text(data))


def download_logo(url):
    ensure_cache()
    target = join(CACHE_DIR, hashlib.md5(url.encode("utf-8")).hexdigest())
    if not exists(target) or getsize(target) == 0:
        data = http_get(url, limit=2 * 1024 * 1024)
        with open(target, "wb") as f:
            f.write(data)
    return target


# ---------------------------------------------------------------------------
# bouquet export
# ---------------------------------------------------------------------------
def export_bouquet(name, stations):
    """Write the stations to userbouquet.lululla_<name>.<tv|radio>."""
    btype = "radio" if "radio" in name.lower() else "tv"
    tag = "2" if btype == "radio" else "1"
    safe = sub(r"[^\w]+", "_", name).strip("_").lower() or "radiogit"
    bouquet = "userbouquet.lululla_%s.%s" % (safe, btype)
    lines = ["#NAME %s (%s)" % (name, btype.upper())]
    for st in stations:
        url = st["url"].replace(":", "%3a")
        title = st["name"].replace(":", "%3a")
        lines.append("#SERVICE %s:0:%s:0:0:0:0:0:0:0:%s:%s" % (
            SERVICE_TYPE, tag, url, title))
        lines.append("#DESCRIPTION %s" % st["name"])
    with io.open(join("/etc/enigma2", bouquet), "w", encoding="utf-8") as f:
        f.write(u"\n".join(lines) + u"\n")

    index = join("/etc/enigma2", "bouquets.%s" % btype)
    content = u""
    if exists(index):
        with io.open(index, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    if bouquet not in content:
        with io.open(index, "a", encoding="utf-8") as f:
            f.write(u'#SERVICE 1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "%s" '
                    u'ORDER BY bouquet\n' % bouquet)
    Utils.ReloadBouquets()
    return len(stations)


# ---------------------------------------------------------------------------
# list widget
# ---------------------------------------------------------------------------
class RadioGitList(MenuList):
    ITEM_H = 60

    def __init__(self, width_fhd=1110):
        MenuList.__init__(self, [], True, eListboxPythonMultiContent)
        self.width_fhd = width_fhd
        self.l.setItemHeight(scaler.px(self.ITEM_H))
        self.l.setFont(0, gFont("Regular", scaler.font(32)))
        self._icons = {}

    def icon(self, kind):
        if kind not in self._icons:
            self._icons[kind] = loadPNG(image("ico_" + kind))
        return self._icons[kind]

    def build(self, item):
        h = scaler.px(self.ITEM_H)
        ico = scaler.px(40)
        text_x = scaler.px(76)
        return [
            item,
            MultiContentEntryPixmap(
                pos=(scaler.px(18), (h - ico) // 2), size=(ico, ico),
                png=self.icon(item["kind"])),
            MultiContentEntryText(
                pos=(text_x, 0),
                size=(scaler.px(self.width_fhd) - text_x - scaler.px(20), h),
                font=0, text=item["name"], color=0xECE6F5,
                color_sel=0xFFFFFF, flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER),
        ]

    def set_items(self, items, index=0):
        self.l.setList([self.build(i) for i in items])
        if items:
            self.moveToIndex(min(index, len(items) - 1))

    def current_item(self):
        cur = self.getCurrent()
        return cur[0] if cur else None


# ---------------------------------------------------------------------------
# screens
# ---------------------------------------------------------------------------
class RadioGitMain(Screen):
    # NOTE: Screen is a dict - never shadow dict methods (items, keys,
    # values, get, ...) with attributes, enigma2 calls them on close.

    def __init__(self, session):
        self.skin = load_skin("main.xml")
        Screen.__init__(self, session)
        self.setTitle(TITLE_PLUG)

        self["title"] = Label(TITLE_PLUG)
        self["name"] = Label(_("Loading data... Please wait"))
        self["status"] = Label("")
        self["text"] = Label("")
        self["poster"] = Pixmap()
        self["menulist"] = RadioGitList()
        self["key_red"] = Label(_("Exit"))
        self["key_yellow"] = Label(_("Export bouquet"))
        self["key_blue"] = Label(_("Search"))
        self["key_info"] = Label(_("Info"))
        self["version"] = Label("v%s  ·  by Lululla" % __version__)

        # navigation stack: one frame per opened folder / playlist
        self.stack = []
        self.entries = []
        self.busy = False
        self._side_token = None
        self._picload = ePicLoad()
        self._side_timer = make_timer(self.update_side_panel)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions",
             "EPGSelectActions"],
            {
                "up": lambda: self.move("up"),
                "down": lambda: self.move("down"),
                "left": lambda: self.move("pageUp"),
                "right": lambda: self.move("pageDown"),
                "ok": self.ok,
                "cancel": self.back,
                "red": self.exit,
                "yellow": self.export,
                "blue": self.search,
                "info": lambda: self.session.open(RadioGitInfo),
            }, -1)

        self.onLayoutFinish.append(self.load_root)
        self.onLayoutFinish.append(UpdateNotifier(self).start)
        self.onClose.append(self.stop_timers)

    # -- helpers ----------------------------------------------------------
    def stop_timers(self):
        self._side_timer.stop()

    def run(self, label, func, callback, *args):
        """Run blocking func(*args) in a thread, callback on the GUI loop."""
        if self.busy:
            return
        self.busy = True
        self["status"].setText(label)

        def done(result):
            self.busy = False
            callback(result)

        def failed(failure):
            self.busy = False
            err = failure.value
            msg = str(err) if isinstance(err, NetworkError) else \
                _("Network error, try again later")
            print("[RadioGit] error:", failure.getErrorMessage())
            self["status"].setText(msg)
            if not self.stack:
                self["name"].setText(_("No data available"))

        deferToThread(func, *args).addCallbacks(done, failed)

    @property
    def frame(self):
        return self.stack[-1] if self.stack else None

    def show_frame(self):
        frame = self.frame
        items = frame["filtered"] if frame.get("filtered") is not None \
            else frame["items"]
        self.entries = items
        self["menulist"].set_items(items, frame.get("index", 0))
        if frame["kind"] == KIND_PLAYLIST:
            self["key_yellow"].setText(_("Export bouquet"))
        self.on_selection()

    def push(self, title, kind, items, source=None):
        if self.frame:
            self.frame["index"] = self["menulist"].getSelectedIndex()
        self.stack.append({"title": title, "kind": kind, "items": items,
                           "source": source, "index": 0, "filtered": None})
        self.show_frame()

    def breadcrumb(self):
        parts = [f["title"] for f in self.stack[1:]]
        return "  ›  ".join(parts) if parts else REPO.split("/")[-1]

    # -- loading ----------------------------------------------------------
    def load_root(self):
        self.run(_("Loading folders..."), list_folder,
                 lambda items: self._folder_loaded(TITLE_PLUG, items),
                 BRANCH, "")

    def _folder_loaded(self, title, items):
        if not items:
            self["status"].setText(_("This folder is empty"))
            return
        self.push(title, KIND_FOLDER, items)

    def _playlist_loaded(self, item, stations):
        if not stations:
            self["status"].setText(_("No stations found in this playlist"))
            return
        self.push(item["name"], KIND_PLAYLIST, stations, item)

    # -- navigation -------------------------------------------------------
    def move(self, direction):
        getattr(self["menulist"], direction)()
        self.on_selection()

    def on_selection(self):
        frame = self.frame
        item = self["menulist"].current_item()
        self["name"].setText(self.breadcrumb())
        if not frame or not item:
            self["status"].setText(_("No results"))
            return
        idx = self["menulist"].getSelectedIndex() + 1
        total = len(self.entries)
        if frame["kind"] == KIND_PLAYLIST:
            self["status"].setText(_("Station %d / %d") % (idx, total))
        else:
            self["status"].setText(_("Item %d / %d") % (idx, total))
            self["key_yellow"].setText(
                _("Export bouquet") if item["kind"] == KIND_PLAYLIST else "")
        self["text"].setText("")
        # debounce: logo download only once the cursor rests
        self._side_timer.start(250, True)

    def ok(self):
        item = self["menulist"].current_item()
        if not item or self.busy:
            return
        if item["kind"] == KIND_FOLDER:
            self.run(_("Loading folder..."), list_folder,
                     lambda items: self._folder_loaded(item["name"], items),
                     item["sha"], item["path"])
        elif item["kind"] == KIND_PLAYLIST:
            self.run(_("Loading playlist..."), load_playlist,
                     lambda st: self._playlist_loaded(item, st), item["url"])
        else:
            self.session.open(RadioGitPlayer, self.entries,
                              self["menulist"].getSelectedIndex())

    def back(self):
        if self.busy:
            return
        frame = self.frame
        if frame and frame.get("filtered") is not None:
            frame["filtered"] = None
            frame["index"] = 0
            self.show_frame()
        elif len(self.stack) > 1:
            self.stack.pop()
            self.show_frame()
        else:
            self.exit()

    def exit(self):
        clear_cache()
        self.close()

    # -- search -----------------------------------------------------------
    def search(self):
        if not self.frame or self.busy:
            return
        self.session.openWithCallback(
            self._search_done, VirtualKeyBoard,
            title=_("Search in this list..."), text="")

    def _search_done(self, text):
        if not text:
            return
        frame = self.frame
        needle = text.lower()
        found = [i for i in frame["items"] if needle in i["name"].lower()]
        if not found:
            self.session.open(MessageBox, _("No results for '%s'") % text,
                              MessageBox.TYPE_INFO, timeout=5)
            return
        frame["filtered"] = found
        frame["index"] = 0
        self.show_frame()
        self["status"].setText(_("%d results for '%s' (EXIT = all)") % (
            len(found), text))

    # -- bouquet ----------------------------------------------------------
    def export(self):
        frame = self.frame
        if not frame or self.busy:
            return
        if frame["kind"] == KIND_PLAYLIST:
            playlist, stations = frame["source"], frame["items"]
        else:
            playlist = self["menulist"].current_item()
            if not playlist or playlist["kind"] != KIND_PLAYLIST:
                return
            stations = None
        self.session.openWithCallback(
            lambda yes: yes and self._export(playlist, stations),
            MessageBox,
            _("Export '%s' to a favourites bouquet?\n\n"
              "It may take some time depending on the number of "
              "stations.") % playlist["name"],
            MessageBox.TYPE_YESNO)

    def _export(self, playlist, stations):
        if stations is None:
            self.run(_("Loading playlist..."), load_playlist,
                     lambda st: self._export(playlist, st or []),
                     playlist["url"])
            return
        try:
            count = export_bouquet(playlist["name"], stations) \
                if stations else 0
        except Exception as e:
            print("[RadioGit] export error:", e)
            count = 0
        if count:
            self.session.open(
                MessageBox,
                _("Bouquet created with %d stations") % count,
                MessageBox.TYPE_INFO, timeout=5)
        else:
            self.session.open(MessageBox, _("Export failed"),
                              MessageBox.TYPE_ERROR, timeout=5)
        self.on_selection()

    # -- side panel -------------------------------------------------------
    def update_side_panel(self):
        item = self["menulist"].current_item()
        if not item:
            return
        token = object()
        self._side_token = token
        if item["kind"] == KIND_STATION:
            lines = [item["name"]]
            if item.get("group"):
                lines.append(_("Genre: %s") % item["group"])
            lines += ["", item["url"]]
            self["text"].setText("\n".join(lines))
        elif item["kind"] == KIND_PLAYLIST:
            self["text"].setText(
                _("Playlist: %s\n\nOK = open\nYELLOW = export bouquet")
                % item["path"])
        else:
            self["text"].setText(_("Folder: %s\n\nOK = open") % item["path"])

        url = item.get("logo", "")
        if url.startswith("http"):
            deferToThread(download_logo, url).addCallbacks(
                lambda p: self._side_token is token and self.show_logo(p),
                lambda f: self._side_token is token and
                self.show_logo(image("nologo")))
        else:
            self.show_logo(image("nologo"))

    def show_logo(self, path):
        widget = self["poster"]
        if not widget.instance or not exists(path):
            return
        size = widget.instance.size()
        try:
            fb = AVSwitch().getFramebufferScale()
        except Exception:
            fb = (1, 1)
        self._picload.setPara([size.width(), size.height(), fb[0], fb[1],
                               0, 1, "#00000000"])
        try:
            if exists("/var/lib/dpkg/status"):  # DreamOS
                self._picload.startDecode(path, False)
            else:
                self._picload.startDecode(path, 0, 0, False)
            ptr = self._picload.getData()
        except Exception as e:
            print("[RadioGit] logo decode:", e)
            ptr = None
        if ptr is not None:
            widget.instance.setPixmap(ptr)
            widget.show()
        elif path != image("nologo"):
            self.show_logo(image("nologo"))


# keep the old class name importable for third-party callers
m3uiptv1 = RadioGitMain


class RadioGitInfo(Screen):

    def __init__(self, session):
        self.skin = load_skin("info.xml")
        Screen.__init__(self, session)
        self.setTitle(_("RadioGit Info"))
        self["title"] = Label(_("WELCOME TO RADIOGIT PLUGIN BY LULULLA"))
        self["text"] = ScrollLabel("")
        self["poster"] = Pixmap()
        self["qr_paypal"] = Pixmap()
        self["qr_kofi"] = Pixmap()
        self["lbl_paypal"] = Label("PayPal")
        self["lbl_kofi"] = Label("Ko-fi")
        self["coffee"] = Label(
            u"☕  " + _("Do you like RadioGit? Buy me a coffee"))
        self["key_ok"] = Label(_("Close"))
        self["key_scroll"] = Label(_("Scroll"))
        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions"],
            {"ok": self.close, "cancel": self.close,
             "up": self["text"].pageUp, "down": self["text"].pageDown,
             "left": self["text"].pageUp, "right": self["text"].pageDown},
            -2)
        self.onLayoutFinish.append(self.fill)

    def fill(self):
        for widget, png in (("poster", "logo.png"),
                            ("qr_paypal", "qr_paypal.png"),
                            ("qr_kofi", "qr_kofi.png")):
            if self[widget].instance:
                self[widget].instance.setPixmap(
                    loadPNG(join(SKIN_PATH, "info", png)))
        text = "\n".join([
            "RadioGit Plugin  v" + __version__,
            _("Created by: Lululla"),
            _("Playlists: github.com/%s") % REPO,
            "",
            _("Features:"),
            _(" • Browse thousands of radio playlists by genre and country"),
            _(" • Play stations, next/previous with CH+/CH-"),
            _(" • Search inside any folder or playlist"),
            _(" • Export a playlist to a favourites bouquet"),
            _(" • Hybrid skin for HD / FHD / WQHD / UHD"),
            "",
            _("Keys in the browser:"),
            _(" OK = open folder / playlist, play station"),
            _(" EXIT = back   RED = quit"),
            _(" YELLOW = export bouquet   BLUE = search"),
            "",
            _("Keys in the player:"),
            _(" CH+/CH- or ▲/▼ = next/previous station"),
            _(" INFO = stream details   STOP/EXIT = back"),
            "",
            _("Enjoy your music!"),
        ])
        self["text"].setText(text)


# ---------------------------------------------------------------------------
# player
# ---------------------------------------------------------------------------
class TvInfoBarShowHide(object):
    """Infobar show/hide driven by OK, auto-hide after 10 seconds."""
    STATE_HIDDEN = 0
    STATE_SHOWN = 1
    skipToggleShow = False

    def __init__(self):
        self["ShowHideActions"] = ActionMap(
            ["InfobarShowHideActions"],
            {"toggleShow": self.toggleShow, "hide": self.hide}, 0)
        self.__state = self.STATE_SHOWN
        self.hideTimer = make_timer(self.doTimerHide)
        self.hideTimer.start(10000, True)
        self.onShow.append(self.__onShow)
        self.onHide.append(self.__onHide)

    def __onShow(self):
        self.__state = self.STATE_SHOWN
        self.hideTimer.start(10000, True)

    def __onHide(self):
        self.__state = self.STATE_HIDDEN

    def doShow(self):
        self.show()

    def doTimerHide(self):
        self.hideTimer.stop()
        if self.__state == self.STATE_SHOWN:
            self.hide()

    def toggleShow(self):
        if self.__state == self.STATE_HIDDEN:
            self.show()
        else:
            self.hide()

    def lockShow(self):
        self.show()

    def unlockShow(self):
        pass


class RadioGitPlayer(
    InfoBarBase,
    InfoBarMenu,
    InfoBarSeek,
    InfoBarAudioSelection,
    InfoBarSubtitleSupport,
    InfoBarNotifications,
    TvInfoBarShowHide,
    Screen
):
    ENABLE_RESUME_SUPPORT = False
    ALLOW_SUSPEND = True

    def __init__(self, session, stations, index):
        Screen.__init__(self, session)
        self.skinName = "MoviePlayer"
        for cls in (InfoBarBase, InfoBarMenu, InfoBarSeek,
                    InfoBarAudioSelection, InfoBarSubtitleSupport,
                    InfoBarNotifications, TvInfoBarShowHide):
            cls.__init__(self)
        self.stations = stations
        self.index = index
        self.srefInit = self.session.nav.getCurrentlyPlayingServiceReference()
        self["actions"] = ActionMap(
            ["MoviePlayerActions", "MovieSelectionActions",
             "MediaPlayerActions", "EPGSelectActions", "OkCancelActions",
             "InfobarActions", "DirectionActions", "InfobarSeekActions"],
            {
                "info": self.show_info,
                "stop": self.leave,
                "cancel": self.leave,
                "back": self.leave,
                "leavePlayer": self.leave,
                "channelUp": self.next_station,
                "channelDown": self.previous_station,
                "up": self.next_station,
                "down": self.previous_station,
            }, -1)
        self.onFirstExecBegin.append(self.play)

    @property
    def station(self):
        return self.stations[self.index]

    def play(self):
        st = self.station
        self.setTitle(st["name"])
        self.session.nav.stopService()
        self.session.nav.playService(service_ref(st["url"], st["name"]))

    def next_station(self):
        self.index = (self.index + 1) % len(self.stations)
        self.play()

    def previous_station(self):
        self.index = (self.index - 1) % len(self.stations)
        self.play()

    def doEofInternal(self, playing):
        # live radio stream dropped: try to reconnect
        if self.execing and playing:
            self.play()

    def show_info(self):
        st = self.station
        lines = [st["name"], st["url"]]
        try:
            info = self.session.nav.getCurrentService().info()
            for label, key in (
                    (_("Codec"), iServiceInformation.sTagCodec),
                    (_("Audio codec"), iServiceInformation.sTagAudioCodec),
                    (_("Title"), iServiceInformation.sTagTitle)):
                value = info.getInfoString(key)
                if value:
                    lines.append("%s: %s" % (label, value))
        except Exception:
            pass
        self.session.open(MessageBox, "\n".join(lines), MessageBox.TYPE_INFO)

    def showAfterSeek(self):
        self.doShow()

    def leave(self):
        self.session.nav.stopService()
        if self.srefInit:
            self.session.nav.playService(self.srefInit)
        aspect_manager.restore_aspect()
        self.close()


# ---------------------------------------------------------------------------
# plugin entry points
# ---------------------------------------------------------------------------
def main(session, **kwargs):
    session.open(RadioGitMain)


def Plugins(**kwargs):
    from Plugins.Plugin import PluginDescriptor
    return [
        PluginDescriptor(
            name="RadioGit",
            description=DESC_PLUGIN,
            where=PluginDescriptor.WHERE_PLUGINMENU,
            icon="plugin.png",
            fnc=main),
        PluginDescriptor(
            name="RadioGit",
            description=DESC_PLUGIN,
            where=PluginDescriptor.WHERE_EXTENSIONSMENU,
            fnc=main),
    ]
