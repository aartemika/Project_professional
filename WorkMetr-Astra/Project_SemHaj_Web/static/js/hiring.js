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
    const toggle = byId("hire-switch");
    let historical = new URLSearchParams(location.search).has("category");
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
        archive.hidden = business && !historical;
        byId("hire-live").hidden = historical;
        toggle.textContent = historical ? "К подбору команды" : "Открыть архив по сферам";
        toggle.previousElementSibling.textContent = historical
            ? "Архивная выборка по сферам" : "Подбор по вакансиям hh.ru и SuperJob";
    }
    byId("modes").addEventListener("click", displayMode);
    toggle.onclick = () => {
        historical = !historical;
        displayMode();
    };
    displayMode();

    function stop() {
        controller?.abort();
        controller = null;
        submitting = false;
        run.disabled = false;
        run.textContent = "Сравнить города";
        status.textContent = "";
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
            experience: row.querySelector(".hire-exp")};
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
        const hint = row.querySelector(".hire-skill-suggestions");
        const skills = [...document.querySelectorAll("#skill-list option")].map(option => option.value);
        const suggest = () => {
            const parts = field.skills.value.split(",");
            const prefix = parts.at(-1).trim().toLowerCase();
            const used = new Set(parts.slice(0,-1).map(value => value.trim().toLowerCase()));
            hint.replaceChildren();
            for (const value of skills.filter(skill => skill.toLowerCase().startsWith(prefix) && !used.has(skill.toLowerCase()) && skill.toLowerCase() !== prefix).slice(0,3)) {
                const button = element("button", value);
                button.type = "button";
                button.onclick = () => {
                    parts[parts.length - 1] = value;
                    field.skills.value = parts.map(part => part.trim()).join(", ") + ", ";
                    field.skills.focus();
                    field.skills.dispatchEvent(new Event("input", {bubbles:true}));
                    updatePlan();
                };
                hint.append(button);
            }
        };
        field.skills.addEventListener("focus", suggest);
        field.skills.addEventListener("input", suggest);
        field.skills.oninput = () => {
            stop();
            const terms = field.skills.value.split(",").map(x => x.trim()).filter(Boolean);
            field.skills.setCustomValidity(terms.length > 8 || terms.some(x => x.length > 60)
                ? "До восьми навыков, каждый до 60 символов." : "");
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
            offer: Number(field.offer.value.replaceAll(" ", "")), skills: field.skills.value.split(",").map(skill => skill.trim()).filter(Boolean).join(", "),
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
        const progress = () => status.textContent = "Проверяем hh.ru и SuperJob · готово городов " + samples.size + " из " + total;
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
        metrics.append(metric("Медиана", row.typical === null ? "—" : money(row.typical)),
            metric("Объявления", known ? (row.hh || 0) + (row.sj || 0) : "—"),
            metric("Работодатели", row.employers || "—"));
        box.append(metrics);
        if (row.typical !== null) {
            metrics.append(metric("На должность в месяц", money(row.typical * role.qty)));
            const [low, , high] = row.band;
            box.append(element("p", "Центральные 50% предложений на человека · " + money(low) + " – " + money(high)));
            if (role.offer) {
                const covered = row.pay.filter(amount => amount <= role.offer).length;
                const mark = role.offer < low ? "ниже диапазона" : role.offer > high ? "выше диапазона" : "в пределах диапазона";
                box.append(element("p", "Ваш оклад " + money(role.offer) + " " + mark +
                    ". В " + covered + " из " + row.pay.length + " объявлений сумма на руки не выше вашей." +
                    (role.offer < row.typical ? " До медианы на человека ещё " + money(row.typical - role.offer) + "." : ""), "hire-insight"));
            }
        } else if (row.pay.length) {
            box.append(element("p", "На руки в месяц · " + row.pay.map(money).join(", ") +
                ". Для медианы нужно пять сумм."));
        } else if (row.hh !== null) {
            box.append(element("p", row.hh ? "В выборке нет сопоставимых месячных сумм на руки." : "На hh.ru нет подтверждённых совпадений."));
        }
        if (row.gross?.length) {
            const n = row.gross.length;
            const median = (row.gross[Math.floor((n - 1) / 2)] + row.gross[Math.floor(n / 2)]) / 2;
            box.append(element("p", "До вычета налогов · " + (n < 5 ? row.gross.map(money).join(", ")
                : "медиана " + money(median) + " по " + n + " объявлениям")));
        }
        if (role.skills && known && row.before_skills) {
            box.append(element("p", "Все навыки («" + role.skills + "») упомянуты в " +
                (row.hh + row.sj) + " из " + row.before_skills + " объявлений. Использованы доступные фрагменты и часть полных карточек hh.ru."));
        }
        const notes = ["hh.ru · " + (row.hh ?? "нет ответа"), "SuperJob · " + (row.sj ?? "нет ответа")];
        if (row.hh !== null) notes.push("Сопоставимых зарплат · " + row.pay.length);
        if (row.estimated) notes.push("Из них пересчитано с вахты · " + row.estimated);
        if (row.duplicates) notes.push("Вероятные повторы между площадками · " + row.duplicates);
        if (row.excluded) notes.push("Исключено по условиям или из-за нехватки сведений · " + row.excluded);
        box.append(element("small", notes.join("   /   ")));
        if (row.notes.length) box.append(element("small", row.notes.join(" "), "hire-note"));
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
        for (const [label, line] of lines) {
            const item = element("span");
            item.append(element("b", label + " · "), line);
            box.append(item);
        }
        box.overview = {
            lines: lines.map(pair => pair.join(" · ")),
            cities: order.map(c => [c.city + (c.partial ? " *" : ""),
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
            card.open = open.has(result.city) || (order.length === 1 && !submitting);
            const summary = element("summary");
            const name = element("div", undefined, "hire-name");
            const title = element("div", result.city);
            if (result.partial) title.append(element("small", "Часть данных недоступна"));
            name.append(title);
            summary.append(name);
            summary.append(metric("Объявления по должностям", result.known ? result.activity : "—"),
                metric("Оценено позиций", result.coverage + " из " + team.length),
                metric("Бюджет по медианам", result.cost === null ? "—" : money(result.cost)));
            card.append(summary);
            const insight = element("div", undefined, "hire-insight");
            if (result.cost !== null) {
                insight.append(element("strong", "Сценарии бюджета на руки · " + money(result.low) + " – " + money(result.high) + " в месяц"));
            } else {
                const missing = result.rows.filter(row => row.typical === null).map(row => row.role.title);
                insight.append(element("strong", "Для полного бюджета не хватает зарплат по позициям — " + missing.join(", ")));
            }
            if (result.gap) {
                insight.append(element("p", "До медианы по указанным окладам нужно добавить " + money(result.gap) +
                    " в месяц. Проверьте позиции — " + result.gaps.map(row => row.role.title).join(", ")));
            } else if (result.rows.some(row => row.role.offer && row.typical !== null)) {
                insight.append(element("p", "По всем сопоставимым позициям ваш оклад на уровне медианы или выше."));
            }
            const scarce = result.rows.filter(row => row.hh !== null && row.sj !== null && !row.hh && !row.sj);
            if (scarce.length) insight.append(element("p", "Нет совпадений по заданным условиям — " + scarce.map(r => r.role.title).join(", ")));
            card.append(insight);
            const breakdown = element("div", undefined, "hire-breakdown");
            breakdown.append(element("strong", "Бюджет на руки за месяц"));
            for (const {role, typical, pay} of result.rows) {
                const line = element("div");
                line.append(element("span", role.title + " × " + role.qty),
                    element("small", typical == null ? "Мало данных" : "Медиана " + money(typical) + " · сумм " + pay.length),
                    element("b", typical == null ? "Без оценки" : money(typical * role.qty)));
                breakdown.append(line);
            }
            card.append(breakdown);
            result.rows.forEach((row, i) => {
                const box = roleDetail(row);
                const examples = box.querySelector("details");
                if (examples) {
                    examples.dataset.key = result.city + i;
                    examples.open = open.has(examples.dataset.key);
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
    const lines = [];
    const full = cities.filter(c => c.cost != null);
    const names = items => items.map(c => c.city).join(", ");
    const budget = (group, price, label) => {
        const min = Math.min(...group.map(price)), max = Math.max(...group.map(price));
        const best = group.filter(c => price(c) === min);
        lines.push([label, names(best) + " — " + money(min) + " на руки в месяц." +
            (group.length === 1 ? " Сравнить пока не с чем." : min === max ? " Суммы одинаковы." :
            " До максимума (" + names(group.filter(c => price(c) === max)) + ") — " + money(max-min) + ".")]);
    };
    if (full.length) budget(full, c => c.cost, full.length > 1 ? "Минимальный бюджет команды" : "Бюджет команды");
    lines.push(["Все должности оценены", full.length ? names(full) + "." : "Ни в одном городе. Для каждой должности нужно пять зарплат на руки."]);
    if (full.length < cities.length && cities.length > 1) {
        const shared = team.map((_,i) => i).filter(i => cities.every(c => c.rows[i].typical != null));
        if (shared.length) {
            const roles = shared.map(i => team[i].title + " × " + team[i].qty);
            budget(cities, c => shared.reduce((sum,i) => sum + c.rows[i].typical * team[i].qty, 0),
                "Общая часть команды (" + roles.join(", ") + ")");
        } else lines.push(["Сравнение", "Нет должности с достаточным числом зарплат во всех городах с ответом."]);
    }
    const peak = Math.max(...cities.map(c => c.activity));
    lines.push(["Объявления работодателей", peak ? names(cities.filter(c => c.activity === peak)) +
        " — " + peak + " в сумме по должностям. По объявлениям нельзя определить срок найма." :
        "В полученных данных совпадений нет. Проверьте опыт и навыки."]);
    if (order.some(c => c.partial)) lines.push(["Ограничение", "Часть данных недоступна (*). Сравнение предварительное."]);
    return lines;
}
