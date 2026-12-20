(() => {
    function node(tag, value) {
        const element = document.createElement(tag);
        element.textContent = value;
        return element;
    }

    window.drawCitySummary = (target, cities, titles, seeker = false) => {
        if (!target) return;
        target.replaceChildren();
        target.charts = [];
        target.hidden = !cities.length;
        if (!cities.length) return;
        for (const [index, title] of titles.entries()) {
            const panel = node("section", "");
            const heading = node("h3", title);
            panel.append(heading);
            const ratios = seeker && !index && cities.some(city => city[3] != null);
            let rows = cities.map(city => [city[0], city[index + 1], city[3]]);
            if (seeker && !ratios) rows.sort((a,b) => (b[1] ?? -1) - (a[1] ?? -1));
            const known = rows.filter(([, value]) => Number.isFinite(value));
            if (seeker && index) {
                rows = known;
                if (rows.length < 2) {
                    panel.append(node("p", rows.length
                        ? "Сравнить города пока нельзя. Медиана есть только в одном городе — " + rows[0][0] + " · " + rows[0][1].toLocaleString("ru") + " ₽."
                        : "Для сравнения нужно хотя бы пять месячных сумм на руки в каждом городе. Пока их недостаточно."));
                    target.append(panel);
                    continue;
                }
            }
            const max = ratios ? 100 : Math.max(0, ...known.map(([, value]) => value));
            const valueFor = (value, base) => ratios ? (base && value != null ? 100 * value / base : null) : value;
            const format = (value, base) => valueFor(value, base).toLocaleString("ru-RU", {maximumFractionDigits: ratios ? 1 : 0}) + (ratios ? "%" : index ? " ₽" : "");
            const note = known.length || seeker ? "" : index
                ? "Для расчёта нужны минимум пять месячных сумм на руки по каждой позиции."
                : "Нет подтверждённых данных.";
            if (note) panel.append(node("p", note));
            if (seeker) panel.classList.add("seeker-chart");
            if (ratios) {
                panel.classList.add("seeker-chart-ratio");
                heading.title = "Доля считается среди вакансий, у которых удалось проверить условия работы.";
            }
            for (const [name, value, base] of rows) {
                const row = node("div", "");
                const track = node("span", "");
                track.setAttribute("aria-hidden", "true");
                const fill = node("i", "");
                fill.style.width = (max && value ? 100 * valueFor(value, base) / max : 0) + "%";
                track.append(fill);
                const amount = node("strong", Number.isFinite(value) ? format(value, base) : "—");
                if (ratios && base && value != null) amount.title = value + " из " + base + " проверенных вакансий";
                row.append(node("span", name), track, amount);
                panel.append(row);
            }
            target.append(panel);
            target.charts.push({title, rows: rows.map(([name, value, base]) =>
                [ratios && base ? name + " (" + value + " из " + base + ")" : name, valueFor(value, base)]), note, unit: ratios ? "%" : index ? " ₽" : ""});
        }
    };
})();
