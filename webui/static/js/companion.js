/* companion.js - Tier 66, full screen since Tier 68
 *
 * The Dodo window (companion.html): the window Wave starts with, the avatar
 * over the whole screen (webui/app.py's _open_companion). It shows the same
 * avatar as the dashboard's Dodo page (js/avatar.js builds it into #mount and
 * follows the bridge's avatar_state / avatar_speech events, which
 * webui/bridge.py's _push() sends here too). The bottom-right button, Esc
 * and the right-click "Open dashboard" hide this window and show the
 * dashboard; right-click "Quit Wave" quits.
 */
(function () {
    const mount = document.getElementById("mount");
    const menu = document.getElementById("menu");
    const hint = document.getElementById("hint");
    const ACTIONS = { show: "companion_show_dashboard", quit: "quit_wave" };

    function closeMenu() { menu.classList.add("hidden"); }
    function openDashboard() { closeMenu(); wave.call("companion_show_dashboard"); }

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

    // Tier 67/68: the bottom-right button opens the dashboard - so does Esc,
    // the key that leaves a full-screen window (it first closes the menu).
    document.getElementById("open-dashboard").addEventListener("click", openDashboard);
    document.addEventListener("keydown", (e) => {
        if (e.key !== "Escape") return;
        e.preventDefault();
        if (!menu.classList.contains("hidden")) closeMenu();
        else openDashboard();
    });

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
