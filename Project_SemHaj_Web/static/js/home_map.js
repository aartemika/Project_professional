/* Карта главной: нажатие на город раскрывает карточку с короткими фактами. Работает без интернета. */
(function () {
    const container = document.getElementById("city-map");
    if (!container) return;
    const points = JSON.parse(document.getElementById("map-data").textContent);
    const panel = document.getElementById("city-panel");
    const specialization = container.dataset.mode === "specialization";
    const SCALE = 1000;
    const SHARE_COLORS = ["#ab98ce", "#9381bd", "#7863a4", "#614888", "#443364", "#182a47"];
    const COEFFICIENT_COLORS = ["#98551d", "#d49959", "#ffda9f", "#f7f4ed", "#b9a6d8", "#7761a5", "#402c68"];
    const COLORS = specialization ? COEFFICIENT_COLORS : SHARE_COLORS;
    const maxShare = Math.max(...points.map((p) => p.share), 1);
    const maxCount = Math.max(...points.map((p) => p.count), 1);
    const radius = (count) => 9 + 6 * Math.sqrt(count / maxCount);
    const rad = Math.PI / 180;
    const [lat1, lat2, lat0, lon0] = [52 * rad, 64 * rad, 60 * rad, 100 * rad];
    const n = (Math.sin(lat1) + Math.sin(lat2)) / 2;
    const c = Math.cos(lat1) ** 2 + 2 * n * Math.sin(lat1);
    const rho = (lat) => Math.sqrt(c - 2 * n * Math.sin(lat)) / n;
    function project(lon, lat) {
        const theta = n * (lon * rad - lon0);
        const r = rho(lat * rad);
        return L.latLng((rho(lat0) - r * Math.cos(theta)) * SCALE, r * Math.sin(theta) * SCALE);
    }
    const position = (p) => specialization ? (Math.log2(Math.max(p.coefficient, 0.5)) + 1) / 2 : p.share / maxShare;
    function colorFor(pos) {
        const place = Math.min(Math.max(pos, 0), 1) * (COLORS.length - 1);
        const low = Math.floor(place), high = Math.min(low + 1, COLORS.length - 1);
        const ch = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
        const [a, b] = [ch(COLORS[low]), ch(COLORS[high])];
        return "rgb(" + a.map((v, i) => Math.round(v + (b[i] - v) * (place - low))).join(",") + ")";
    }
    const el = (tag, text, cls) => { const x = document.createElement(tag); if (text !== undefined) x.textContent = text; if (cls) x.className = cls; return x; };

    function stat(label, value) {
        const box = el("div");
        box.append(el("span", label), el("b", value));
        return box;
    }

    function factList(title, items) {
        if (!items.length) return [];
        const list = el("ul", undefined, "sc-facts");
        items.forEach(([main, note]) => {
            const li = el("li", main);
            li.append(el("small", note));
            const match = note.match(/^(\d+(?:[,.]\d+)?)%/);
            if (match) { const track=el('div',undefined,'map-fact-track'),fill=el('i');fill.style.width=Math.max(0,Math.min(100,Number(match[1].replace(',','.'))))+'%';track.setAttribute('aria-hidden','true');track.append(fill);li.append(track); }
            list.append(li);
        });
        return [el("h4", title), list];
    }

    function showCity(point) {
        panel.setAttribute("aria-live","polite");panel.replaceChildren(el("span", "Показатели города", "map-panel-eyebrow"),el("h3", point.city));
        if (point.badge) panel.append(el("span", point.badge, "sc-badge"));
        const stats = el("div", undefined, "sc-panel-stats");
        stats.append(stat(specialization ? "Вакансий по профессии" : "Вакансий", point.vacancies.replace(/\s\S+$/, "")));
        stats.append(stat("Обычная зарплата", point.typical || 'Нет данных'));
        const share=stat(specialization ? 'Доля сферы в вакансиях города' : 'Доля вакансий среди городов выборки', String(point.share).replace('.',',')+'%');
        const track=el('div',undefined,'map-fact-track'),fill=el('i');fill.style.width=Math.max(0,Math.min(100,point.share))+'%';track.setAttribute('aria-hidden','true');track.append(fill);share.append(track);stats.append(share);
        panel.append(stats);
        panel.append(...factList("Чаще других ищут", point.famous.map((i) => [i.category, i.share + " вакансий города, в среднем " + i.average])));
        panel.append(...factList("Лучше всего платят", point.paid.map((i) => [i.category, "обычно " + i.salary + ", у лучших предложений от " + i.top])));
        const actions = el("div", undefined, "sc-panel-actions");
        const pick = el("a", "Подобрать город", "sc-btn-small");
        pick.href = "/navigator";
        const compare = el("a", "Полный анализ города", "sc-btn-small sc-btn-small-ghost");
        compare.href = "/analysis?view=city&a=" + encodeURIComponent(point.city);
        actions.append(pick, compare);
        panel.append(actions);
    }

    const map = L.map(container, { crs: L.CRS.Simple, minZoom: -4, maxZoom: 3, zoomSnap: 0.25, scrollWheelZoom: false, attributionControl: false });
    map.fitBounds(L.latLngBounds(points.map((p) => project(p.lon, p.lat))).pad(0.4));
    let selected = null;
    const select = (marker, point) => {
        if (selected) selected.setStyle({ weight: 2, color: "#ffffff" });
        selected = marker;
        marker.setStyle({ weight: 4, color: "#203344" });
        showCity(point);
    };
    const markers = [...points].sort((a, b) => b.count - a.count).map((point) => {
        const color = point.count ? colorFor(position(point)) : "#c5ccd3";
        const marker = L.circleMarker(project(point.lon, point.lat), { radius: radius(point.count), weight: 2, color: "#ffffff", fillColor: color, fillOpacity: 0.7 })
            .bindTooltip(point.city, { direction: "top", offset: [0, -4], className: "map-tooltip", opacity: 1 }).addTo(map);
        marker.on("click", () => select(marker, point));
        const target=marker.getElement();if(target){target.setAttribute('role','button');target.setAttribute('tabindex','0');target.setAttribute('aria-label',point.city);target.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(marker,point);}});}
        return [marker, point];
    });
    const legend = L.control({ position: "bottomleft" });
    legend.onAdd = () => {
        const box = L.DomUtil.create("div", "map-legend");
        box.append(el("b", specialization ? "Цвет - специализация города" : "Цвет - доля вакансий в выборке"));
        const bar = el("div", undefined, "map-legend-bar");
        bar.style.background = "linear-gradient(to right," + COLORS.join(",") + ")";
        box.append(bar);
        const scale = el("div", undefined, "map-legend-scale");
        (specialization ? ["реже", "как везде", "чаще"] : ["меньше", "", "больше"]).forEach((t) => scale.append(el("span", t)));
        box.append(scale, el("b", "Размер точки - количество вакансий", "map-legend-title"));
        L.DomEvent.disableClickPropagation(box);return box;
    };
    legend.addTo(map);
    fetch(container.dataset.outline).then((r) => r.json()).then((outline) => {
        const shape = L.geoJSON(outline, { interactive: false, coordsToLatLng: (co) => project(co[0], co[1]),
            style: { className: "country", color: "#8595ae", weight: 1.2, fillColor: "#ced8e6", fillOpacity: 1 } }).addTo(map).bringToBack();
        // Географическая сетка в той же проекции, что и контур страны.
        const grid = { interactive: false, color: "#706786", opacity: 0.33, weight: 1, dashArray: "3 6" };
        for (let lat = 40; lat <= 80; lat += 10) {
            const parallel = [];
            for (let lon = 10; lon <= 200; lon += 2) parallel.push(project(lon, lat));
            L.polyline(parallel, grid).addTo(map).bringToBack();
        }
        for (let lon = 20; lon <= 200; lon += 20) {
            L.polyline([project(lon, 35), project(lon, 83)], grid).addTo(map).bringToBack();
        }
        map.fitBounds(shape.getBounds(), { padding: [12, 12], animate: false });
    });
    if (markers.length) select(...markers[0]);
    if (window.ResizeObserver) new ResizeObserver(()=>map.invalidateSize({pan:false})).observe(container);
})();
