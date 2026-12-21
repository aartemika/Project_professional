/* Небольшие фрагменты настоящих страниц в навигации. */
(function () {
    if (window.name === "workmetr-navigation-preview") return;

    const links = document.querySelectorAll(".nav-primary[data-preview]");
    if (!links.length) return;

    const desktop = window.matchMedia("(min-width: 801px) and (min-height: 440px)");
    const mouse = window.matchMedia("(any-hover: hover)");
    const frames = new Map();
    const card = document.createElement("div");
    card.className = "wm-nav-preview";
    card.hidden = true;
    card.setAttribute("aria-hidden", "true");
    card.innerHTML = '<div class="wm-preview-stage"><span class="wm-preview-status">Загружаем превью…</span></div>' +
        '<div class="wm-preview-caption"><strong></strong><p></p></div>';
    document.body.append(card);

    const stage = card.querySelector(".wm-preview-stage");
    const status = card.querySelector(".wm-preview-status");
    let active = null;
    let showTimer;
    let hideTimer;

    // Убираем окружение страницы только внутри уменьшенной копии.
    const frameStyles = `
        html { overflow: hidden; }
        body { margin: 0; overflow: hidden; pointer-events: none; }
        body > header, body > footer { display: none !important; }
        body main.container { width: 960px !important; max-width: none !important;
            margin: 0 !important; padding: 22px !important; }
        main > h1 { font-size: 32px !important; margin: 0 0 18px !important; }
        *, *::before, *::after { animation: none !important; transition: none !important; }
        body[data-nav-fragment="home"] main > :not(#map):not(script) { display: none !important; }
        body[data-nav-fragment="home"] #map { margin: 0 !important; }
        body[data-nav-fragment="home"] .map-insights { display: none !important; }
        body[data-nav-fragment="home"] .sc-mapwrap { grid-template-columns: minmax(0, 1fr) 260px !important; }
        body[data-nav-fragment="home"] #city-map { height: 480px !important; }
        body[data-nav-fragment="selection"] #modes,
        body[data-nav-fragment="selection"] main > .nv-panel,
        body[data-nav-fragment="selection"] #rank-box > .nv-panel { display: none !important; }
        body[data-nav-fragment="selection"] .nv-live-cta { display: none !important; }
        body[data-nav-fragment="analysis"] #city-box > .nv-panel { display: none !important; }
        body[data-nav-fragment="jobs"] main.container { width: 672px !important; padding: 24px !important; }
        body[data-nav-fragment="jobs"] .sj-header { padding: 20px; margin-bottom: 14px; }
        body[data-nav-fragment="jobs"] .sj-search { padding: 16px; gap: 12px; }
    `;

    function getFrame(link) {
        if (frames.has(link)) return frames.get(link);

        const frame = document.createElement("iframe");
        frame.className = "wm-preview-frame";
        frame.dataset.fragment = link.dataset.preview;
        frame.name = "workmetr-navigation-preview";
        frame.title = "Превью — " + link.getAttribute("aria-label");
        frame.tabIndex = -1;
        frame.inert = true;
        frame.hidden = true;
        frame.addEventListener("load", () => {
            try {
                const doc = frame.contentDocument;
                if (!doc.querySelector("main.container")) throw new Error("Missing page");
                doc.body.dataset.navFragment = link.dataset.preview;
                const style = doc.createElement("style");
                style.textContent = frameStyles;
                doc.head.append(style);
                frame.dataset.ready = "true";
                frame.contentWindow.dispatchEvent(new Event("resize"));
                if (active === link) status.hidden = true;
            } catch {
                frame.dataset.failed = "true";
                if (active === link) status.textContent = "Превью сейчас недоступно";
            }
        });
        frame.src = link.href;
        frames.set(link, frame);
        stage.append(frame);
        return frame;
    }

    function close() {
        clearTimeout(showTimer);
        clearTimeout(hideTimer);
        if (active) active.classList.remove("is-previewing");
        active = null;
        card.hidden = true;
    }

    function show(link) {
        if (!desktop.matches) return;
        clearTimeout(hideTimer);
        if (active) active.classList.remove("is-previewing");
        active = link;
        active.classList.add("is-previewing");
        const frame = getFrame(link);
        frames.forEach((item) => { item.hidden = item !== frame; });
        status.hidden = frame.dataset.ready === "true";
        status.textContent = frame.dataset.failed ? "Превью сейчас недоступно" : "Загружаем превью…";
        card.querySelector("strong").textContent = link.getAttribute("aria-label");
        card.querySelector("p").textContent = link.dataset.previewDescription;
        card.hidden = false;
        const bounds = link.getBoundingClientRect();
        const scale = document.body.currentCSSZoom || parseFloat(getComputedStyle(document.body).zoom) || 1;
        const left = Math.max(12, Math.min((bounds.left + bounds.width / 2) / scale - card.offsetWidth / 2,
            document.documentElement.clientWidth / scale - card.offsetWidth - 12));
        card.style.left = left + "px";
        card.style.top = Math.min(bounds.bottom / scale + 12, window.innerHeight / scale - card.offsetHeight - 12) + "px";
    }

    function scheduleClose() {
        clearTimeout(showTimer);
        clearTimeout(hideTimer);
        hideTimer = setTimeout(close, 140);
    }

    links.forEach((link) => {
        link.setAttribute("aria-description", link.dataset.previewDescription);
        if (new URL(link.href).pathname === location.pathname ||
                (link.dataset.preview === "home" && location.pathname === "/")) {
            link.setAttribute("aria-current", "page");
        }
        link.addEventListener("pointerenter", (event) => {
            if (event.pointerType === "touch" || !mouse.matches) return;
            clearTimeout(showTimer);
            clearTimeout(hideTimer);
            showTimer = setTimeout(() => show(link), 180);
        });
        link.addEventListener("pointerleave", scheduleClose);
        link.addEventListener("focus", () => {
            if (link.matches(":focus-visible")) show(link);
        });
        link.addEventListener("blur", close);
        link.addEventListener("click", close);
    });

    card.addEventListener("pointerenter", () => clearTimeout(hideTimer));
    card.addEventListener("pointerleave", scheduleClose);
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") close();
    });
    document.addEventListener("pointerdown", (event) => {
        if (!card.contains(event.target) && !event.target.closest(".nav-primary")) close();
    });
    window.addEventListener("scroll", close, { passive: true });
    window.addEventListener("resize", close);
})();
