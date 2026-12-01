"""Tier 24: pywebview entry point for Wave's HTML/CSS/JS UI.

Deliberately tiny - everything that matters is in bridge.py (the backend
seam) and static/ (the page itself). This module's only job is: create
the WaveWebBridge, point a pywebview window at static/index.html with the
bridge as its js_api, hand the bridge a reference to the window so it can
push events (`bridge.set_window`), and start the GUI loop.

The window is sized the way ui/main_window.py's MainWindow.init_ui() sizes
the desktop one (1520x940, capped to 94%/90% of the screen, centred) with
the same black background, so both UIs open looking the same.
"""
import logging
import os

logger = logging.getLogger("WebUI")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DEFAULT_W, DEFAULT_H = 1520, 940


def _display_scale() -> float:
    """Windows' display scaling - 1.25 at 125%. pywebview multiplies a
    window's size and position by it (GetDpiForWindow), while its screens
    list reports physical pixels at scale 1.0 (seen on the owner's 125%
    laptop): sizes worked out from that list came out 1.25x too big - the
    floating avatar opened almost entirely off the screen (Tier 67)."""
    try:
        import ctypes  # noqa: PLC0415
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96.0)
    except Exception:
        return 1.0


def _work_area():
    """(left, top, right, bottom) of the main screen without the taskbar, in
    the logical pixels pywebview places windows in - or None if unknown."""
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        rect = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            return None
        scale = _display_scale()
        return rect.left / scale, rect.top / scale, rect.right / scale, rect.bottom / scale
    except Exception:
        return None


def _initial_size(webview):
    """MainWindow.init_ui(): min(1520, 94% of the screen) x min(940, 90%) -
    of the work area in logical pixels (Tier 67: physical ones made the
    window taller than a 125%-scaled screen)."""
    area = _work_area()
    if area is not None:
        avail_w, avail_h = area[2] - area[0], area[3] - area[1]
        return min(DEFAULT_W, int(avail_w * 0.94)), min(DEFAULT_H, int(avail_h * 0.90))
    try:
        screen = webview.screens[0]
        avail_w, avail_h = int(screen.width), int(screen.height) - 48   # leave room for the taskbar
        return min(DEFAULT_W, int(avail_w * 0.94)), min(DEFAULT_H, int(avail_h * 0.90))
    except Exception:
        return DEFAULT_W, DEFAULT_H


COMPANION_HEIGHT = 220          # the floating avatar's height; its width follows the photo
COMPANION_MARGIN = 24           # from the screen's corner, as avatar/window.py places it


def _companion_geometry(webview, aspect: float):
    """(width, height, x, y) of the floating avatar, in logical pixels: the
    photo's shape, COMPANION_HEIGHT tall, at the bottom right of the main
    screen's work area (above the taskbar). x/y are None when the work area
    can't be read (pywebview centres it)."""
    height = COMPANION_HEIGHT
    width = max(140, min(440, int(round(height * (aspect or 1.0)))))
    area = _work_area()
    if area is None:
        return width, height, None, None
    left, top, right, bottom = area
    return (width, height, max(int(left), int(right - width - COMPANION_MARGIN)),
            max(int(top), int(bottom - height - COMPANION_MARGIN)))


def _open_companion(webview, bridge, aspect: float):
    """Tier 66: the floating, always-on-top avatar - Wave web's port of the
    desktop UI's avatar/window.py: frameless, dragged from anywhere on it,
    and it doesn't take the focus from what you're doing when it opens."""
    width, height, x, y = _companion_geometry(webview, aspect)
    companion = webview.create_window(
        "Wave", url=os.path.join(STATIC_DIR, "companion.html"), js_api=bridge,
        width=width, height=height, x=x, y=y, resizable=False, frameless=True, easy_drag=True,
        on_top=True, focus=False, background_color="#000000",
    )
    bridge.set_companion(companion)
    try:
        companion.events.closed += lambda: bridge.set_companion(None)
    except Exception:
        logger.debug("couldn't hook the avatar window's closed event", exc_info=True)
    return companion


def run():
    import webview
    from webui.bridge import WaveWebBridge

    bridge = WaveWebBridge()
    width, height = _initial_size(webview)
    # Tier 66: as on the desktop, the avatar shows at start once it's built,
    # and the dashboard starts hidden behind it unless Settings -> Avatar
    # says to show it too (Ctrl+Alt+W / the avatar's right-click open it).
    plan = bridge.avatar_startup_plan()
    window = webview.create_window(
        "Wave AI — Desktop Assistant",
        url=os.path.join(STATIC_DIR, "index.html"),
        js_api=bridge,
        width=width,
        height=height,
        min_size=(960, 640),
        background_color="#000000",
        hidden=plan["dashboard_hidden"],
    )
    bridge.set_window(window)
    bridge._window_hidden = plan["dashboard_hidden"]
    # Tier 67: "open dashboard" / "dashboard band karo" work whether or not
    # the avatar window is open (it may be hidden, or no avatar built yet).
    bridge.register_dashboard_controller()
    bridge._open_companion = lambda: _open_companion(webview, bridge, bridge.avatar_startup_plan()["aspect"])
    if plan["companion"]:
        _open_companion(webview, bridge, plan["aspect"])

    def on_closing():
        # Detach first: background threads (mic worker, stats, services)
        # can still push an event while they wind down, and pywebview logs
        # every evaluate_js on the disposed WebView2 as an ERROR.
        bridge.set_window(None)
        bridge.register_dashboard_controller(False)
        companion = getattr(bridge, "_companion", None)
        bridge.set_companion(None)
        try:
            bridge.cancel_reply()
            worker = getattr(bridge, "_mic_worker", None)
            if worker is not None:
                worker.stop()
            bridge._reminder_worker.stop()
            bridge._shutdown_services()
        except Exception:
            logger.debug("shutdown cleanup failed", exc_info=True)
        # Closing the dashboard quits Wave (as on the desktop) - the floating
        # avatar goes with it, or pywebview would keep running for it alone.
        if companion is not None:
            try:
                companion.destroy()
            except Exception:
                logger.debug("couldn't close the avatar window", exc_info=True)

    try:
        window.events.closing += on_closing
    except Exception:
        logger.debug("couldn't hook the window closing event", exc_info=True)
    webview.start()


if __name__ == "__main__":
    run()
