(() => {
    const byId = id => document.getElementById(id);
    const form = byId("hire-form");
    const roles = byId("hire-roles");
    const results = byId("hire-results");
    const status = byId("hire-status");
    const run = byId("hire-run");
    const sort = byId("hire-sort");
    const cities = Array.from(form.querySelectorAll("[name=city]"));
    const selectedCities = () => cities.filter(box => box.checked).map(box => box.value);
    const labels = JSON.parse(byId("directions").textContent);
    const heading = document.querySelector("main h1");
    const seekerTitle = heading.textContent;
    const archive = byId("classic-navigator");
    const loader = byId("hire-loading");
    const progressText = byId("hire-progress");
    const fields = new Map();
    const samples = new Map();
    let controller;
    let submitting = false;
    const money = n => Math.round(n).toLocaleString("ru-RU") + " ₽";

    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function displayMode() {
        const business = document.querySelector('#modes [data-mode="business"]').classList.contains("active");
        byId("hiring").hidden = !business;
        heading.textContent = business ? "Где собрать команду?" : seekerTitle;
        archive.hidden = business;
    }
    byId("modes").addEventListener("click", displayMode);
    displayMode();

    function stop() {
        controller?.abort();
        controller = null;
        submitting = false;
        run.disabled = false;
        run.textContent = "Сравнить города";
        status.textContent = "";
        loader.hidden = true;
        results.hidden = true;
        samples.clear();
    }

    function label(value) {
        return [labels.job[value.job] || value.job_text, labels.sector[value.sector]].filter(Boolean).join(" · ");
    }

    function choose(row, value) {
        const field = fields.get(row);
        field.choice = value;
        const feedback = row.querySelector(".hire-recognition");
        feedback.textContent = "Ищем · " + label(value);
        if (!value.job_text && !value.sector) {
            const literal = element("button", "Искать по точному названию");
            literal.type = "button";
            literal.onclick = () => {
                stop();
                choose(row, {job_text: field.input.value.trim()});
            };
            feedback.append(literal);
        }
        const broader = field.input.value.trim().replace(/^(ведущий|старший|младший|senior|lead|middle|junior)[ -]+/i, "");
        if (broader && broader !== field.input.value.trim()) {
            const relax = element("button", "Убрать уровень · " + broader);
            relax.type = "button";
            relax.onclick = () => {
                field.input.value = broader;
                field.input.dispatchEvent(new Event("input"));
                run.focus();
            };
            feedback.append(relax);
        }
        updatePlan();
    }

    async function recognize(row, field, signal) {
        const text = field.input.value.trim();
        const feedback = row.querySelector(".hire-recognition");
        feedback.textContent = "Проверяем название…";
        let result;
        try {
            const response = await fetch(form.dataset.parse + "?" + new URLSearchParams({q: text}), {signal});
            if (!response.ok) throw new Error();
            result = await response.json();
        } catch {
            if (signal.aborted) return;
            result = {message: "Распознавание недоступно. Укажите точное название."};
        }
        if (signal.aborted) return;
        if (result.job || result.job_text) {
            choose(row, result);
            return;
        }
        feedback.textContent = result.sector ? "Добавьте должность к отрасли." :
            result.message || "Уточните должность.";
        const options = result.partial ? [result.partial] : (result.choices || []);
        if (!result.sector && /\p{L}/u.test(text)) options.push({job_text: text});
        for (const option of options) {
            if (!option.job && !option.job_text) continue;
            const button = element("button", option.job_text === text ? "Искать как название вакансии" : label(option));
            button.type = "button";
            button.onclick = () => choose(row, option);
            feedback.append(button);
        }
    }

    function parse(row, field) {
        clearTimeout(field.timer);
        if (!field.task && field.input.value.trim()) {
            field.request = new AbortController();
            field.task = recognize(row, field, field.request.signal);
        }
        return field.task;
    }

    function addRow() {
        stop();
        const row = byId("hire-row").content.firstElementChild.cloneNode(true);
        const input = row.querySelector(".hire-query");
        const field = {input, qty: row.querySelector(".hire-qty"),
            offer: row.querySelector(".hire-offer"), skills: row.querySelector(".hire-skills input"),
            experience: row.querySelector(".hire-exp"), skillNames: new Set()};
        fields.set(row, field);
        roles.append(row);
        input.oninput = () => {
            stop();
            clearTimeout(field.timer);
            field.request?.abort();
            field.task = field.choice = null;
            row.querySelector(".hire-recognition").replaceChildren();
            field.timer = setTimeout(() => parse(row, field), 350);
            updatePlan();
        };
        field.experience.onchange = stop;
        field.qty.oninput = updatePlan;
        field.offer.oninput = () => {
            const digits = field.offer.value.replace(/\D/g, "");
            const caret = field.offer.value.slice(0, field.offer.selectionStart).replace(/\D/g, "").length;
            field.offer.value = digits.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
            let index = 0, passed = 0;
            while (index < field.offer.value.length && passed < caret) {
                if (field.offer.value[index++] !== " ") passed++;
            }
            field.offer.setSelectionRange(index, index);
            const value = Number(digits);
            field.offer.setCustomValidity(!digits || value >= 1 && value <= 100000000
                ? "" : "Введите оклад от 1 до 100 000 000 ₽");
            updatePlan();
        };
        const tags = row.querySelector(".hire-skill-tags");
        const addSkill = () => {
            const value = field.skills.value.trim().replace(/\s+/g, " ");
            if (!value) return;
            field.skills.value = "";
            if ([...field.skillNames].some(skill => skill.toLowerCase() === value.toLowerCase())) return;
            if (field.skillNames.size >= 8) {
                status.textContent = "Можно указать до восьми навыков на должность.";
                return;
            }
            field.skillNames.add(value);
            const tag = element("button", value + " ×");
            tag.type = "button";
            tag.setAttribute("aria-label", "Удалить " + value);
            tag.onclick = () => {
                field.skillNames.delete(value);
                tag.remove();
                stop();
                field.skills.focus();
            };
            tags.append(tag);
            stop();
        };
        field.skills.onchange = addSkill;
        field.skills.onkeydown = event => {
            if ((event.key === "Enter" || event.key === ",") && !event.isComposing) {
                event.preventDefault();
                addSkill();
            }
        };
        row.querySelector(".hire-remove").onclick = () => {
            clearTimeout(field.timer);
            field.request?.abort();
            fields.delete(row);
            row.remove();
            stop();
            updatePlan();
        };
        updatePlan();
        if (fields.size > 1) input.focus({preventScroll: true});
    }

    function plan() {
        return Array.from(fields.values(), field => ({
            ...field.choice,
            title: field.choice ? label(field.choice) : field.input.value.trim(),
            experience: field.experience.value,
            offer: Number(field.offer.value.replaceAll(" ", "")), skills: [...field.skillNames].join(", "),
            qty: Number(field.qty.value)
        }));
    }

    function updatePlan() {
        const lines = byId("hire-lines");
        lines.replaceChildren();
        const team = plan();
        let people = 0;
        let valid = true;
        for (const [row, field] of fields) {
            row.querySelector(".hire-remove").hidden = fields.size === 1;
            valid = valid && field.qty.validity.valid && field.offer.validity.valid;
        }
        byId("hire-add").disabled = fields.size >= 5;
        for (const role of team) {
            people += role.qty;
            if (!role.title) continue;
            const line = element("div");
            line.append(element("span", role.title + " × " + role.qty));
            lines.append(line);
        }
        byId("hire-total").textContent = valid ? people.toLocaleString("ru-RU") + " чел." : "—";
        if (valid && team.every(role => role.offer)) {
            lines.append(element("strong", "На руки в месяц · " + money(team.reduce((sum, role) =>
                sum + role.qty * role.offer, 0))));
        }
        if (samples.size) {
            if (valid) render();
            else results.hidden = true;
        }
    }

    function updateCities() {
        stop();
        const count = selectedCities().length;
        byId("hire-count").textContent = count + " из " + cities.length;
        byId("hire-all").textContent = count === cities.length ? "Снять все отметки" : "Выбрать все";
    }
    byId("hire-all").onclick = () => {
        const check = !cities.every(box => box.checked);
        cities.forEach(box => box.checked = check);
        updateCities();
    };
    cities.forEach(box => box.onchange = updateCities);
    form.elements.format.onchange = form.elements.employment.onchange = stop;
    byId("hire-add").onclick = addRow;
    addRow();
    updateCities();

    async function fetchMarket(city, role, signal) {
        const body = new FormData();
        for (const key of ["csrf_token", "format", "employment"]) body.set(key, form.elements[key].value);
        for (const key of ["job", "job_text", "sector", "experience", "skills"]) body.set(key, role[key] || "");
        body.set("city", city);
        try {
            const response = await fetch(form.action, {method: "POST", body, signal});
            if (!response.ok) throw new Error();
            return await response.json();
        } catch {
            return {hh: null, sj: null, notes: ["Ошибка запроса. Обновите страницу и повторите поиск."],
                typical: null, pay: [], examples: [], leaders: []};
        }
    }

    form.onsubmit = async event => {
        event.preventDefault();
        if (submitting) return;
        const queue = selectedCities();
        if (!queue.length) {
            status.textContent = "Выберите хотя бы один город.";
            form.querySelector("details").open = true;
            return;
        }
        stop();
        submitting = true;
        loader.hidden = false;
        progressText.textContent = "Уточняем должности и условия найма.";
        run.disabled = true;
        controller = new AbortController();
        const {signal} = controller;
        await Promise.all(Array.from(fields, ([row, field]) => parse(row, field)));
        if (signal.aborted) return;
        const team = plan();
        const keys = new Set(team.map(r => [r.job || r.job_text, r.sector, r.experience, [...new Set(r.skills.toLowerCase().split(", "))].sort()].join("|").toLowerCase()));
        if (team.some(r => !r.job && !r.job_text) || keys.size !== team.length) {
            stop();
            status.textContent = keys.size !== team.length
                ? "Повторяется должность с теми же условиями. Укажите общее число сотрудников в одной строке."
                : "Уточните должность или выберите предложенный вариант.";
            return;
        }
        run.textContent = "Сравниваем…";
        const total = queue.length;
        const progress = () => progressText.textContent = "Проверяем hh.ru и SuperJob · готово городов " + samples.size + " из " + total;
        progress();
        async function worker() {
            while (queue.length && !signal.aborted) {
                const city = queue.shift();
                const data = [];
                for (const role of team) {
                    data.push(await fetchMarket(city, role, signal));
                    if (signal.aborted) return;
                }
                samples.set(city, data);
                progress();
                updatePlan();
            }
        }
        await Promise.all(Array.from({length: Math.min(3, total)}, worker));
        if (signal.aborted) return;
        controller = null;
        submitting = false;
        run.disabled = false;
        run.textContent = "Сравнить заново";
        loader.hidden = true;
        const failed = [...samples.values()].flat().some(d => d.hh === null || d.sj === null);
        status.textContent = failed ? "Часть источников недоступна. Можно повторить поиск." : "";
        updatePlan();
    };

    function compare(city, data, team) {
        const rows = data.map((market, i) => ({...market, role: team[i]}));
        const complete = rows.every(row => row.typical !== null);
        const cost = complete ? rows.reduce((sum, row) => sum + row.typical * row.role.qty, 0) : null;
        const activity = rows.reduce((sum, row) => sum + (row.hh || 0) + (row.sj || 0), 0);
        const coverage = rows.filter(row => row.typical !== null).length;
        const low = rows.reduce((sum, row) => sum + (row.band?.[0] || 0) * row.role.qty, 0);
        const high = rows.reduce((sum, row) => sum + (row.band?.[2] || 0) * row.role.qty, 0);
        const gaps = rows.filter(row => row.role.offer && row.typical > row.role.offer);
        const gap = gaps.reduce((sum, row) => sum + (row.typical - row.role.offer) * row.role.qty, 0);
        return {city, rows, cost, activity, coverage, low, high, gap, gaps, known: rows.some(row => row.hh !== null || row.sj !== null),
            partial: rows.some(row => row.notes.length || row.hh === null || row.sj === null)};
    }

    function compareOrder(a, b) {
        if (sort.value === "coverage" && a.coverage !== b.coverage) return b.coverage - a.coverage;
        if (sort.value === "cost") {
            const price = (a.cost ?? Infinity) - (b.cost ?? Infinity);
            if (price) return price;
        }
        return Number(b.known) - Number(a.known) || b.activity - a.activity || a.city.localeCompare(b.city, "ru");
    }

    function metric(title, value) {
        const box = element("div");
        box.append(element("small", title), element("strong", value));
        return box;
    }

    function roleDetail(row) {
        const box = element("section", undefined, "hire-detail");
        const role = row.role;
        box.append(element("h3", role.title + " × " + role.qty + (role.experience ? " · " + role.experience : "")));
        const known = row.hh !== null || row.sj !== null;
        const metrics = element("div", undefined, "hire-metrics");
        metrics.append(metric("Медиана на человека", row.typical == null ? "-" : money(row.typical)),
            metric("На " + role.qty + " чел. в месяц", row.typical == null ? "-" : money(row.typical * role.qty)),
            metric("Объявления", known ? (row.hh || 0) + (row.sj || 0) : "-"),
            metric("Работодатели", row.employers || "-"));
        box.append(metrics);
        if (row.typical != null) {
            const [low, , high] = row.band;
            box.append(element("p", "Диапазон центральных 50% зарплат на руки · " + money(low) + " - " + money(high) + " на человека"));
            if (role.offer) {
                const covered = row.pay.filter(amount => amount <= role.offer).length;
                const delta = role.offer - row.typical;
                const mark = delta ? "на " + money(Math.abs(delta)) + (delta < 0 ? " ниже" : " выше") + " медианы" : "на уровне медианы";
                box.append(element("p", "Ваш оклад " + money(role.offer) + " " + mark +
                    ". В " + covered + " из " + row.pay.length + " объявлений предлагают столько же или меньше.", "hire-insight"));
            }
        } else if (row.pay.length) {
            box.append(element("p", "Отдельные предложения на руки · " + row.pay.map(money).join(", ")));
        }
        if (row.leaders.length) box.append(element("p", "Кто нанимает · " + row.leaders.join(", ")));
        if (row.examples.length) {
            const examples = element("details", undefined, "hire-examples");
            examples.append(element("summary", "Посмотреть примеры вакансий"));
            for (const example of row.examples) {
                const link = element("a", example.title + " ↗");
                link.href = example.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                examples.append(link, element("small", [example.source, example.employer, example.salary, example.details].filter(Boolean).join(" · ")));
            }
            box.append(examples);
        }
        return box;
    }

    function render() {
        const team = plan();
        const order = Array.from(samples, ([city, data]) => compare(city, data, team)).sort(compareOrder);
        const list = byId("hire-list");
        const open = new Set(Array.from(list.querySelectorAll("details[open]"), d => d.dataset.key));
        const box = byId("hire-summary");
        const lines = hiringConclusions(order, team, money);
        box.replaceChildren();
        if (submitting) box.append(element("strong", "Промежуточный результат"));
        const budgets = hiringBudgets(order);
        if (budgets.length) {
            for (const item of budgets) {
                const tile = element("div", undefined, "hire-extreme");
                tile.append(element("span", item.label), element("strong", money(item.cost)),
                    element("small", "на руки в месяц"), element("b", item.names));
                box.append(tile);
            }
        } else {
            box.append(element("span", lines[0].join(" · ")));
        }
        const prices = [...new Set(order.map(c => c.cost).filter(Number.isFinite))].sort((a,b) => a-b);
        const planCost = team.every(r => r.offer) ? team.reduce((sum,r) => sum + r.offer * r.qty, 0) : null;
        box.overview = {
            lines: lines.map(pair => pair.join(" · ")),
            cities: order.map(c => [c.city,
                c.coverage + " из " + team.length, c.known ? String(c.activity) : "—",
                c.cost == null ? "—" : money(c.cost)])
        };
        window.drawCitySummary(byId("team-summary"), order.map(result =>
            [result.city, result.known ? result.activity : null, result.cost]),
            ["Объявления по должностям", "Бюджет команды на месяц"]);
        list.replaceChildren();
        order.forEach(result => {
            const card = element("details", undefined, "hire-card");
            card.dataset.key = result.city;
            card.open = open.has(result.city);
            const summary = element("summary");
            const name = element("div", undefined, "hire-name");
            const title = element("div", result.city);
            const ranked = result.cost != null && prices.length > 1;
            const cheapest = ranked && result.cost === prices[0];
            if (ranked && sort.value === "cost") name.append(element("span", String(prices.indexOf(result.cost) + 1)));
            if (cheapest) card.classList.add("hire-best");
            name.append(title);
            summary.append(name);
            const price = metric("На руки в месяц", result.cost == null ? "-" : money(result.cost));
            price.className = "hire-price";
            if (ranked) price.append(element("small", cheapest ? "Самый низкий бюджет" : "+" + money(result.cost - prices[0]) + " к минимуму"));
            const delta = result.cost != null && planCost != null ? result.cost - planCost : null;
            const comparison = delta == null ? metric("Оценено должностей", result.coverage + " из " + team.length)
                : metric(delta > 0 ? "Сверх плана" : delta < 0 ? "Остаток бюджета" : "В пределах плана",
                    delta ? money(Math.abs(delta)) : "Точно по плану");
            summary.append(price, comparison, metric("Объявления", result.known ? result.activity : "-"));
            card.append(summary);
            const insight = element("div", undefined, "hire-insight");
            if (result.cost !== null) {
                insight.append(element("strong", "Ориентиры для команды · " + money(result.low) + " - " + money(result.high) + " в месяц"));
            } else {
                insight.append(element("strong", "Расчёт по отдельным должностям · " + result.coverage + " из " + team.length));
            }
            if (result.gap) {
                insight.append(element("p", "Чтобы поднять оклады до медианы без снижения других ставок, добавьте " + money(result.gap) +
                    " в месяц. Ниже медианы · " + result.gaps.map(row => row.role.title).join(", ")));
            } else if (result.rows.some(row => row.role.offer && row.typical !== null)) {
                insight.append(element("p", "По оценённым должностям указанные оклады на уровне медианы или выше."));
            }
            card.append(insight);
            result.rows.forEach((row, i) => {
                const box = roleDetail(row);
                for (const detail of box.querySelectorAll("details")) {
                    detail.dataset.key = result.city + i + detail.className;
                    detail.open = open.has(detail.dataset.key);
                }
                card.append(box);
            });
            list.append(card);
        });
        results.hidden = false;
    }
    sort.onchange = render;
})();

function hiringConclusions(order, team, money) {
    const cities = order.filter(c => c.known).sort((a,b) => a.city.localeCompare(b.city, "ru"));
    if (!cities.length) return [["Поиск", "Источники не вернули данные. Повторите поиск."]];
    const budgets = hiringBudgets(cities);
    if (budgets.length) return budgets.map(b => [b.label, b.names + " — " + money(b.cost) + " на руки в месяц."]);
    const shared = team.map((_,i) => i).filter(i => cities.every(c => c.rows[i].typical != null));
    if (!shared.length) return [["По должностям", "Откройте город, чтобы посмотреть отдельные предложения."]];
    const roles = shared.map(i => team[i].title + " × " + team[i].qty).join(", ");
    const costs = cities.map(c => ({city:c.city, cost:shared.reduce((sum,i) => sum + c.rows[i].typical * team[i].qty, 0)}));
    return [["Только часть команды (" + roles + ")", hiringBudgets(costs).map(b => b.names + " — " + money(b.cost)).join(" / ") + " в месяц"]];
}

function hiringBudgets(order) {
    const full = order.filter(c => Number.isFinite(c.cost));
    if (!full.length) return [];
    const amounts = full.map(c => c.cost);
    const min = Math.min(...amounts), max = Math.max(...amounts);
    const entry = (label, cost) => ({label, cost, names: full.filter(c => c.cost === cost)
        .map(c => c.city).sort((a,b) => a.localeCompare(b,"ru")).join(", ")});
    if (min === max) return [entry(full.length > 1 ? "Одинаковый бюджет команды" : "Бюджет команды", min)];
    return [entry("Минимальный бюджет команды", min), entry("Максимальный бюджет команды", max)];
}
