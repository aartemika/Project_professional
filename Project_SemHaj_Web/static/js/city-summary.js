(() => {
    function node(tag, value) {
        const element = document.createElement(tag);
        element.textContent = value;
        return element;
    }

    window.drawCitySummary = (target, cities, titles) => {
        if (!target) return;
        target.replaceChildren();
        target.charts = [];
        target.hidden = !cities.length;
        if (!cities.length) return;
        for (const [index, title] of titles.entries()) {
            const panel = node("section", "");
            panel.append(node("h3", title));
            const rows = cities.map(city => [city[0], city[index + 1]]);
            const known = rows.filter(([, value]) => Number.isFinite(value));
            const max = Math.max(0, ...known.map(([, value]) => value));
            const format = value => value.toLocaleString("ru-RU") + (index ? " ₽" : "");
            const leaders = known.filter(([, value]) => value === max);
            let note = index ? "Для расчёта нужны минимум пять месячных сумм на руки по каждой позиции."
                : "Нет подтверждённых данных.";
            if (known.length) {
                if (known.length === 1) note = "Данные для сравнения есть только по одному городу.";
                else if (leaders.length === known.length) note = "Значения одинаковы во всех городах с данными.";
                else if (index) {
                    const low = known.reduce((a, b) => a[1] <= b[1] ? a : b);
                    note = low[0] + " · на " + format(max - low[1]) + " ниже, чем в городе с самой высокой суммой.";
                } else {
                    note = "Больше всего объявлений — " + leaders.map(row => row[0]).join(", ") + ".";
                }
            }
            if (known.length && known.length < rows.length) note += " Есть данные по " + known.length + " из " + rows.length + " городов.";
            panel.append(node("p", note));
            for (const [name, value] of rows) {
                const row = node("div", "");
                const track = node("span", "");
                const fill = node("i", "");
                fill.style.width = (max && value ? 100 * value / max : 0) + "%";
                track.append(fill);
                row.append(node("span", name), track, node("strong", Number.isFinite(value) ? format(value) : "—"));
                panel.append(row);
            }
            target.append(panel);
            target.charts.push({title, rows, note});
        }
    };
})();
