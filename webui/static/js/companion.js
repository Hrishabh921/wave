/* companion.js - Tier 66
 *
 * The floating avatar window (companion.html): the desktop UI's
 * avatar/window.py for Wave web. It shows the same avatar as the Dodo page
 * (js/avatar.js builds it into #mount and follows the bridge's avatar_state /
 * avatar_speech events, which webui/bridge.py's _push() sends here too), and
 * has the desktop one's right-click menu: Show Wave UI, Hide avatar, Quit
 * Wave. Dragging it anywhere moves the window (pywebview's easy_drag).
 */
(function () {
    const mount = document.getElementById("mount");
    const menu = document.getElementById("menu");
    const hint = document.getElementById("hint");
    const ACTIONS = { show: "companion_show_dashboard", hide: "companion_hide", quit: "quit_wave" };

    function closeMenu() { menu.classList.add("hidden"); }

    document.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        menu.classList.remove("hidden");
        const r = menu.getBoundingClientRect();
        menu.style.left = Math.max(4, Math.min(e.clientX, window.innerWidth - r.width - 4)) + "px";
        menu.style.top = Math.max(4, Math.min(e.clientY, window.innerHeight - r.height - 4)) + "px";
    });
    document.addEventListener("pointerdown", (e) => { if (!menu.contains(e.target)) closeMenu(); }, true);
    window.addEventListener("blur", closeMenu);
    menu.addEventListener("click", (e) => {
        const item = e.target.closest("[data-act]");
        if (!item) return;
        closeMenu();
        wave.call(ACTIONS[item.dataset.act]);
    });

    // Tier 67: the bottom-right button opens the dashboard. A press on it or
    // on the menu doesn't drag the window (easy_drag listens on window).
    const openBtn = document.getElementById("open-dashboard");
    openBtn.addEventListener("click", () => wave.call("companion_show_dashboard"));
    [openBtn, menu].forEach((el) => el.addEventListener("mousedown", (e) => e.stopPropagation()));

    wave.on("voice_mode", (p) => { if (p) WaveAvatar.setMicOn(p.mode === "AWAKE"); });
    wave.on("avatar_rebuilt", () => WaveAvatar.reload());

    wave.ready().then(async () => {
        await WaveAvatar.build(mount);
        const r = await wave.call("companion_hint");
        if (r && r.ok && r.text) {
            hint.textContent = r.text;
            hint.classList.remove("hidden");
            setTimeout(() => hint.classList.add("hidden"), 9000);
        }
    });
})();
