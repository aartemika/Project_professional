(() => {
    const menu = document.querySelector(".sky-menu");
    const links = document.getElementById("site-links");
    menu.hidden = false;
    function open(value) {
        menu.setAttribute("aria-expanded", String(value));
        menu.textContent = value ? "Закрыть" : "Меню";
    }
    menu.onclick = () => open(menu.getAttribute("aria-expanded") !== "true");
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
            open(false);
            menu.focus();
        }
    });
    for (const link of links.querySelectorAll(".nav-primary")) {
        if (link.pathname === location.pathname || (location.pathname === "/" && link.dataset.preview === "home"))
            link.setAttribute("aria-current", "page");
    }
    const report = document.getElementById("prof-box");
    if (!report) return;
    let active = [];
    function highlight(event) {
        const row = event.target.closest(".wm-chart-row,tbody tr");
        const city = row?.querySelector(".wm-chart-label span,th")?.firstChild?.textContent;
        active.forEach(el => el.classList.remove("city-highlight"));
        active = [];
        if (!city) return;
        for (const el of report.querySelectorAll(".wm-chart-row,tbody tr")) {
            if (el.querySelector(".wm-chart-label span,th")?.firstChild?.textContent === city) {
                el.classList.add("city-highlight");
                active.push(el);
            }
        }
    }
    report.addEventListener("pointerover", highlight);
    report.addEventListener("pointerleave", highlight);
})();