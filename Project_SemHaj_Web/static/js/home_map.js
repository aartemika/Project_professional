/* Карта главной: нажатие на город раскрывает карточку с короткими фактами. Работает без интернета. */
(function () {
    const container = document.getElementById("city-map");
    if (!container) return;
    const points = JSON.parse(document.getElementById("map-data").textContent);
    const panel = document.getElementById("city-panel");
    const specialization = container.dataset.mode === "specialization";
    const SCALE = 1000;
    const COLORS = ["#54bafa","#2386dc","#105ba8","#0b345f"];
    const maxCount = Math.max(1, ...points.map(point => point.count));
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

    let countryLayer;
    const map = L.map(container, { crs: L.CRS.Simple, minZoom: -4, maxZoom: 3, zoomSnap: 0.25, scrollWheelZoom: false, attributionControl: false });
    map.fitBounds(L.latLngBounds(points.map((p) => project(p.lon, p.lat))).pad(0.4));
    let selected = null;
    const select = (marker, point) => {
        if (selected) selected.setStyle({ weight: 2, color: "#ffffff" });
        selected = marker;
        marker.bringToFront();
        marker.setStyle({ weight: 4, color: "#203344" });
        showCity(point);
        document.querySelectorAll("[data-plot-city]").forEach(button => {
            button.setAttribute("aria-pressed", button.dataset.plotCity === point.city);
        });
    };
    const markers = [...points].sort((a, b) => b.count - a.count).map((point) => {

        const marker = L.circleMarker(project(point.lon, point.lat), { radius: 8, weight: 2, color: "#ffffff", fillColor: COLORS[0], fillOpacity: 0.7 })
            .bindTooltip(point.city, { direction: "top", offset: [0, -4], className: "map-tooltip", opacity: 1 }).addTo(map);
        marker.on("click", () => select(marker, point));
        const target=marker.getElement();if(target){target.setAttribute('role','button');target.setAttribute('tabindex','0');target.setAttribute('aria-label',point.city);target.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(marker,point);}});}
        return [marker, point];
    });
    const legend = L.control({ position: "bottomleft" });
    legend.onAdd = () => {
        const box = L.DomUtil.create("div", "map-legend");
        box.setAttribute("aria-live","polite");
        L.DomEvent.disableClickPropagation(box);return box;
    };
    legend.addTo(map);
    const metrics = document.querySelector(".map-metrics");
    const metricButtons = metrics.querySelectorAll("button");
    function setMetric(pay) {
        const value = p => pay ? p.median : p.count;
        const values = points.map(value).filter(v => v > 0);
        const min = Math.min(...values), max = Math.max(...values);
        const label = v => v.toLocaleString("ru-RU") + (pay ? " ₽" : "");
        for (const [marker,p] of markers) {
            const v = value(p);
            const fraction = !v ? 0 : max === min ? 1 : (v-min)/(max-min);
            marker.setRadius(v ? 7 + 10*Math.sqrt(fraction) : 5);
            marker.setStyle({fillColor:v ? colorFor(fraction) : "#8294a4",fillOpacity:.9});
            const tip = p.city + " · " + (pay ? p.typical || "Нет зарплат" : p.vacancies);
            marker.setTooltipContent(el("span",tip));
            marker.getElement()?.setAttribute("aria-label",tip);
        }
        const box = legend.getContainer();
        const scale = el("div",undefined,"map-legend-scale");
        if (values.length) scale.append(el("span",label(min)),el("span",label(max)));
        const bar = el("div",undefined,"map-legend-bar");
        bar.style.background = "linear-gradient(90deg,"+COLORS.join(",")+")";
        box.replaceChildren(el("b",pay ? "Медиана, ₽ в месяц" : "Число вакансий"));
        if (values.length) box.append(bar,scale);
        else box.append(el("span","Нет данных"));
        box.append(el("small","Источник · hh.ru"));
        metricButtons[0].setAttribute("aria-pressed",!pay);
        metricButtons[1].setAttribute("aria-pressed",pay);
        if (selected) selected.bringToFront();
    }
    metricButtons[0].onclick = () => setMetric(false);
    metricButtons[1].onclick = () => setMetric(true);
    setMetric(false);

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
        countryLayer = shape;
        if (!container.hidden) map.fitBounds(shape.getBounds(), { padding: [12, 12], animate: false });
    });
    const plot = document.getElementById("salary-plot");
    const graph = plot.parentElement;
    const tabs = document.querySelectorAll(".market-switch button");
    const bounds = shapeBounds => map.fitBounds(shapeBounds, {padding:[12,12], animate:false});
    const paid = markers.filter(([,p]) => p.count && p.median > 0);
    const fmt = n => n.toLocaleString("ru-RU");
    if (paid.length) {
        const salaries = paid.map(([,p]) => p.median);
        const low = Math.max(0, Math.floor(Math.min(...salaries)/10000)*10000 - 10000);
        const step = Math.ceil((Math.max(...salaries)-low+1)/20000)*5000;
        const unit = 10 ** Math.max(0, Math.floor(Math.log10(maxCount/4)));
        const max = Math.ceil(maxCount/(4*unit))*4*unit;
        for (let i=0; i<=4; i++) {
            const y = el("span",fmt(low+i*step),"plot-y");
            const x = el("span",fmt(max*i/4),"plot-x");
            y.style.bottom = x.style.left = i*25+"%";
            plot.append(x,y);
        }
        for (const [marker,p] of paid) {
            const dot = el("button","","plot-dot");
            dot.classList.toggle("near-left",p.count < max/2);
            dot.classList.toggle("near-top",p.median > low+3.4*step);
            dot.style.left = 100*p.count/max+"%";
            dot.style.bottom = 100*(p.median-low)/(4*step)+"%";
            const key = el("button",p.city,"plot-key");
            const tip = p.city+" · "+p.vacancies+" · "+p.typical;
            for (const button of [dot,key]) {
                button.type = "button";
                button.dataset.plotCity = p.city;
                button.title = tip;
                button.setAttribute("aria-label",tip);
                button.onclick = () => select(marker,p);
                button.onfocus = button.onmouseenter = () => dot.classList.add("emphasis");
                button.onblur = button.onmouseleave = () => dot.classList.remove("emphasis");
            }
            plot.append(dot);
            document.getElementById("city-index").append(key);
        }
    } else plot.textContent = "Нет сопоставимых зарплат";
    function switchView(useMap) {
        graph.hidden = useMap;
        metrics.hidden = !useMap;
        container.hidden = !useMap;
        tabs[0].setAttribute("aria-pressed",!useMap);
        tabs[1].setAttribute("aria-pressed",useMap);
        if (useMap) {
            map.invalidateSize();
            if (countryLayer) bounds(countryLayer.getBounds());
        }
    }
    tabs[0].onclick = () => switchView(false);
    tabs[1].onclick = () => switchView(true);
    switchView(true);
    if (markers.length) select(...markers[0]);
    if (window.ResizeObserver) new ResizeObserver(()=>map.invalidateSize({pan:false})).observe(container);
})();
