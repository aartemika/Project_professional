/* Подбор города: свои данные и оценки важности, рейтинг городов, вывод и сравнение. */
(function () {
    const $ = (id) => document.getElementById(id);
    let data = JSON.parse($("rating-data").textContent);
    const profiles = JSON.parse($("profiles-data").textContent);
    const params = new URLSearchParams(location.search);
    const MIN_RELIABLE = 30;
    const SALARY_WEIGHT = 10;
    const COLORS = { preferences: "#113957", skills: "#2876aa", salary: "#1765ae", count: "#58bef5", competition: "#3676b0", remote: "#427ab3" };

    const TEXT = {
        seeker: {
            inputs: "Ваши данные",
            salaryLabel: "Какую зарплату вы хотите",
            rangeLabel: "Допуск",
            rangeHint: "Вакансии чуть ниже желаемой зарплаты учитываются наполовину",
            experienceLabel: "Ваш опыт",
            title: "Рейтинг городов для соискателя",
            labels: { count: "Много вакансий", remote: "Удалённая работа" },
            hints: { count: "Шире выбор, из чего выбирать", remote: "Можно работать из дома" },
            direction: { count: 1, remote: 1 },
            good: { count: "много вакансий", remote: "много удалённой работы" },
            bad: { count: "вакансий немного", remote: "удалённой работы мало" },
            salaryRule: "Вакансии от вашей зарплаты считаются полностью, вакансии в пределах допуска ниже неё считаются наполовину",
        },
        business: {
            inputs: "Что вы предлагаете",
            salaryLabel: "Сколько вы готовы платить",
            rangeLabel: "Диапазон",
            rangeHint: "Шире диапазон, больше похожих вакансий для сравнения",
            experienceLabel: "Какой опыт нужен",
            title: "Рейтинг городов для бизнеса",
            labels: { count: "Мало других работодателей", competition: "Много откликов на вакансию", remote: "Можно нанять удалённо" },
            hints: { count: "Меньше вакансий, меньше борьбы за людей", competition: "Больше кандидатов на одно место", remote: "Много удалённых вакансий в этой сфере" },
            direction: { count: -1, competition: 1, remote: 1 },
            good: { count: "вакансий меньше, другие работодатели слабее борются за людей", competition: "на вакансию откликается много людей", remote: "удалённая работа здесь распространена" },
            bad: { count: "вакансий много, работодатели борются за тех же людей", competition: "откликов на вакансию немного", remote: "удалённая работа здесь редкость" },
            salaryRule: "Вакансии, которые платят не больше вашей суммы, считаются полностью, вакансии в пределах диапазона выше неё считаются наполовину",
        },
    };

    const state = {
        mode: $("rating-data").dataset.section === "analysis" ? "overview" : params.get("mode") === "business" ? "business" : "seeker",
        view: params.get("view") === "profession" ? "profession" : "city",
        experience: $("experience").value,
        salary: { seeker: null, business: null },
        edited: { seeker: false, business: false },
        range: { seeker: 10000, business: 30000 },
        weights: { seeker: {}, business: { count: 5, competition: 5, remote: 3 } },
        checked: {},
        compareOpen: false,
    };

    const direction = $("direction-form");
    const isSeeker = () => state.mode === "seeker";
    const saved = {
        seeker: { rows: [], experience: isSeeker() ? state.experience : "" },
        business: { rows: data, experience: isSeeker() ? "" : state.experience }
    };
    if (isSeeker()) data = [];
    let pendingDataset;
    function effectiveWeights() {
        const weights = state.weights[state.mode];
        if (!isSeeker()) return weights;
        // Формат работы учитывается только в совпадениях с предпочтениями.
        return { count: SALARY_WEIGHT / 16 };
    }

    const escapeHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;" }[c]));
    const number = (n) => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    const money = (n) => number(n) + " ₽";
    const decimal = (n) => String(Number(n.toFixed(1))).replace(".", ",");
    const byCity = () => Object.fromEntries(data.map((d) => [d.city, d]));
    const reliable = (d) => d.count >= MIN_RELIABLE;
    const competitionWord = (i) => i === null || i === undefined ? "нет данных" : i >= 150 ? "очень высокая" : i >= 120 ? "высокая" : i <= 80 ? "низкая" : "средняя";
    const isRanking = () => state.mode !== "overview";

    function plural(n, one, few, many) {
        const tail = n % 100, last = n % 10;
        return number(n) + " " + (tail >= 11 && tail <= 14 ? many : last === 1 ? one : last >= 2 && last <= 4 ? few : many);
    }

    const percent = (value) => decimal(value) + "%";

    /* Доля вакансий города по таблице процентилей зарплат. */
    const below = (d, x) => d.distribution.filter((v) => v < x).length / d.distribution.length;
    const upTo = (d, x) => d.distribution.filter((v) => v <= x).length / d.distribution.length;

    function salaryFit(d) {
        const salary = state.salary[state.mode], range = state.range[state.mode];
        if (!salary || !d.distribution.length) return null;
        let full, half;
        if (state.mode === "seeker") {
            full = 1 - below(d, salary);
            half = below(d, salary) - below(d, salary - range);
        } else {
            full = upTo(d, salary);
            half = upTo(d, salary + range) - upTo(d, salary);
        }
        const near = Math.round((upTo(d, salary + range) - below(d, salary - range)) * d.salary_count);
        return { value: full + half / 2, percent: Math.round(full * 100), near };
    }

    /* Шкалу задают города с достаточным числом вакансий: иначе случайные цифры по 3–4 вакансиям исказят её для всех. */
    function scale(key) {
        const known = (rows) => rows.map((d) => d[key]).filter((v) => v !== null && v !== undefined);
        const values = known(data.filter(reliable)).length ? known(data.filter(reliable)) : known(data);
        const low = Math.min(...values), high = Math.max(...values);
        return (v) => v === null || v === undefined || high === low ? 0.5 : Math.min(Math.max((v - low) / (high - low), 0), 1);
    }

    function useSalary() {
        return Boolean(state.salary[state.mode]) && (!isSeeker() || data.some(d => d.distribution.length));
    }

    function rating() {
        const text = TEXT[state.mode], weights = effectiveWeights();
        const scales = isSeeker() ? null : { count: scale("count"), competition: scale("competition"), remote: scale("remote") };
        const includeSalary = useSalary();
        const total = Object.values(weights).reduce((sum, w) => sum + w, 0) + (includeSalary ? SALARY_WEIGHT : 0);
        return data.map((d) => {
            const parts = {};
            let score = 0;
            Object.keys(weights).forEach((key) => {
                let v;
                if (!isSeeker()) v = scales[key](d[key]);
                else if (key === "count") {
                    const local = d.count - (d.exclude_remote || 0);
                    v = local / (local + 30);
                }
                else v = (d.remote ?? 0) / 100;
                if (text.direction[key] < 0) v = 1 - v;
                score += weights[key] * v;
                parts[key] = { v, points: total ? 100 * weights[key] * v / total : 0 };
            });
            const fit = salaryFit(d);
            if (includeSalary) {
                const v = fit ? fit.value : 0;
                score += SALARY_WEIGHT * v;
                parts.salary = { v, points: total ? 100 * SALARY_WEIGHT * v / total : 0 };
            }
            let points = total ? 100 * score / total : 0;
            if (isSeeker()) {
                const preferenceWeight = d.preference_rate != null ? 25 : 0;
                const skillWeight = d.skill_percent != null ? 5 : 0;
                const base = (100 - preferenceWeight - skillWeight) / 100;
                for (const part of Object.values(parts)) part.points *= base;
                points *= base;
                if (preferenceWeight) {
                    const fullShare = d.preference_count / d.count;
                    const value = preferenceWeight * (0.6 * fullShare + 0.4 * d.preference_rate);
                    parts.preferences = {points: value};
                    points += value;
                }
                if (skillWeight) {
                    const value = skillWeight * d.skill_percent / 100;
                    parts.skills = {points: value};
                    points += value;
                }
            }
            return { d, fit, parts, score: points };
        }).filter(x => !isSeeker() || Math.round(x.score) > 0).sort((a, b) => isSeeker()
            ? b.score - a.score || a.d.city.localeCompare(b.d.city, "ru")
            : Number(reliable(b.d)) - Number(reliable(a.d)) || b.score - a.score);
    }

    function salarySentence(x) {
        const salary = money(state.salary[state.mode]);
        if (!x.fit) return { good: "", bad: "по зарплате мало данных" };
        const p = x.fit.percent;
        if (state.mode === "seeker") return { good: p + "% вакансий платят от " + salary, bad: "от " + salary + " платят только " + p + "% вакансий" };
        return { good: "ваша зарплата не ниже, чем в " + p + "% вакансий", bad: "ваша зарплата не ниже только чем в " + p + "% вакансий" };
    }

    function reasons(x) {
        const text = TEXT[state.mode], weights = effectiveWeights();
        const keys = Object.keys(weights).filter((k) => weights[k] > 0);
        const pro = keys.filter((k) => x.parts[k].v >= 0.6).sort((a, b) => x.parts[b].points - x.parts[a].points).slice(0, 2).map((k) => text.good[k]);
        const con = keys.filter((k) => x.parts[k].v <= 0.35).sort((a, b) => weights[b] * (1 - x.parts[b].v) - weights[a] * (1 - x.parts[a].v)).slice(0, 2).map((k) => text.bad[k]);
        if (useSalary()) {
            const sentence = salarySentence(x);
            if (x.fit && x.fit.value >= 0.45) pro.unshift(sentence.good);
            else if (x.fit && x.fit.value < 0.3) con.unshift(sentence.bad);
            if (!x.fit) con.unshift(sentence.bad);
            if (x.fit && x.fit.near < 10) con.push("похожих вакансий мало, оценка приблизительная");
        }
        if (isSeeker() && x.d.preference_count > 0) pro.unshift("По условиям работы подходит " +
            number(x.d.preference_count) + " из " + number(x.d.count) + " объявлений");
        return { pro, con };
    }

    function vacancyLink(city) {
        return '<a class="nv-live-link" href="#openings-' + byCity()[city].anchor + '">Посмотреть вакансии →</a>';
    }

    function renderVerdict(rows) {
        const box = $("verdict");
        const weights = effectiveWeights();
        const empty = !(isSeeker() && data.some(d => d.preference_rate != null || d.skill_percent != null)) && !useSalary() && Object.values(weights).every((w) => !w);
        if (empty) {
            box.innerHTML = "<div class=\"nv-verdict nv-verdict-plain\"><b>Укажите зарплату или оцените хотя бы один пункт</b></div>";
            return;
        }
        if (isSeeker() && !rows.length) {
            box.innerHTML = '<div class="nv-verdict nv-verdict-plain"><b>' +
                (data.length ? "Ни один город не набрал баллов. Попробуйте изменить условия." : "Нет вакансий по этим условиям.") + '</b></div>';
            return;
        }
        if (!rows.length || (!isSeeker() && !reliable(rows[0].d))) {
            box.innerHTML = "<div class=\"nv-verdict nv-verdict-plain\"><b>По этим условиям мало вакансий</b><p class=\"nv-hint\">Выберите другую профессию или другой опыт: для вывода нужно хотя бы " + MIN_RELIABLE + " вакансий в городе.</p></div>";
            return;
        }
        const top = rows[0], why = reasons(top), second = rows[1];
        const score = Math.round(top.score);
        const list = (title, items) => "<div><h4>" + title + "</h4>" + (items.length ? "<ul>" + items.map((t) => "<li>" + escapeHtml(t) + "</li>").join("") + "</ul>" : "<ul><li>ничего заметного</li></ul>") + "</div>";
        let note = "";
        if (second && (isSeeker() || reliable(second.d))) {
            const gap = top.score - second.score;
            note = "<p class=\"nv-verdict-note\">Следом идёт " + escapeHtml(second.d.city) + " (" + Math.round(second.score) + " из 100)" + (gap < 5 ? ": города очень близки, сравните их подробнее." : ".") + "</p>";
        }
        if (isSeeker() && !reliable(top.d)) {
            note += '<p class="nv-verdict-note">Оценка лидера предварительная · ' +
                plural(top.d.count, "вакансия", "вакансии", "вакансий") + ' в выборке.</p>';
        }
        const vacancies = state.mode === "seeker"
            ? '<div class="nv-live-cta"><p><strong>Что есть на рынке сейчас</strong><small>Актуальные предложения · ' +
                escapeHtml(top.d.city) + '</small></p>' + vacancyLink(top.d.city) + '</div>'
            : "";
        box.innerHTML = "<div class=\"nv-verdict\"><div class=\"nv-verdict-main\"><div class=\"nv-ring\" style=\"--p:" + score + "\"><div><b>" + score + "</b><span>из 100</span></div></div>" +
            "<div class=\"nv-verdict-city\"><span>" + (top.d.remote_search ? "Больше всего подходят предложения из города" : "Лучше всего подходит") + "</span><b>" + escapeHtml(top.d.city) + "</b></div></div>" +
            (isSeeker() ? '<div class="leader-data"><span>Вакансий в выборке<b>' + number(top.d.count) +
             '</b></span><span>Медианная зарплата<b>' + (top.d.salary ? money(top.d.salary) : 'Мало данных') + '</b></span></div>' : "") +
            list("Почему", why.pro) + note + vacancies + "</div>";
    }

    function legend() {
        const text = TEXT[state.mode], weights = effectiveWeights();
        const items = [];
        if (isSeeker() && data.some(d => d.preference_rate != null)) items.push(["preferences", "Условия работы"]);
        if (isSeeker() && data.some(d => d.skill_percent != null)) items.push(["skills", "Навыки"]);
        if (useSalary()) items.push(["salary", "Зарплата"]);
        Object.keys(weights).filter((k) => weights[k] > 0).forEach((k) => items.push([k, text.labels[k]]));
        return "<div class=\"nv-legend\">" + items.map(([k, label]) => "<span><i style=\"background:" + COLORS[k] + "\"></i>" + label + "</span>").join("") + "</div>";
    }

    function fitLine(x) {
        if (!state.salary[state.mode] || !x.fit) return "";
        return (state.mode === "seeker" ? x.fit.percent + "% вакансий от " + money(state.salary.seeker) : "ваша зарплата не ниже, чем в " + x.fit.percent + "% вакансий") + " · ";
    }

    function renderRanking() {
        const rows = rating();
        const ranked = new Set(rows.map(x => x.d.city));
        for (const city of Object.keys(state.checked)) {
            if (!ranked.has(city)) delete state.checked[city];
        }
        $("how-text").textContent = isSeeker()
            ? TEXT.seeker.salaryRule + ". Формат работы влияет на оценку, только если он выбран в предпочтениях. Для количества вакансий берём число предложений и делим его на это же число плюс 30. Чем больше предложений уже есть, тем меньше влияет каждое следующее. Количество учитывается автоматически. Когда задана зарплата и для её оценки хватает данных, на количество приходится не более 6% общей оценки. Для каждого объявления проверяем выбранные условия и усредняем долю совпадений по городу. До 15 баллов даёт доля вакансий со всеми выбранными условиями, ещё до 10 — средняя доля совпавших условий. Навыки учитываются от пяти объявлений с тегами."
            : TEXT[state.mode].salaryRule + ". Так получается доля подходящих вакансий в городе. Остальные показатели сравниваются между городами: лучший получает максимум, худший ноль. Затем всё складывается с учётом ваших оценок, зарплата считается самым важным. Оценка показывает, насколько город подходит под ваши условия среди этих городов. Это не прогноз и не оценка самого города.";
        renderVerdict(rows);
        if (direction) {
            const filtered = isSeeker() && rows.some(({d}) => d.preference_count != null);
            window.drawCitySummary($("job-summary"), rows.map(({d}) =>
                [d.city, filtered ? d.preference_count : d.count, d.salary || null]),
                [filtered ? "Совпадения по условиям работы" : "Вакансии по городам", "Медианная зарплата в месяц"]);
        }
        $("rank-title").textContent = TEXT[state.mode].title;
        if (!rows.length) {
            $("ranking").innerHTML = isSeeker() && data.length ? "" : '<p class="nv-hint">Нет вакансий по этим условиям.</p>';
            updateCompareButton();
            return;
        }
        const showVacancies = state.mode === "seeker";
        const missingSalary = isSeeker() && state.salary.seeker && !useSalary();
        const warning = missingSalary ? '<p class="nv-hint">По вашему запросу мало зарплат. Баллы рассчитаны по остальным показателям.</p>' : "";
        const source = showVacancies ? '<p class="nv-hint nv-live-source">Ищем на hh.ru и SuperJob. Вероятные повторы учитываем один раз. Зарплата и доля удалённой работы рассчитаны по данным hh.ru. Для медианы нужно минимум 5 зарплат на руки. Условия работы проверяем по доступным данным обеих площадок.</p>'  : "";
        let html = warning + source + legend() + "<ol class=\"rank\">";
        rows.forEach((x, i) => {
            const d = x.d;
            const stack = Object.keys(x.parts).filter((k) => x.parts[k].points > 0).sort().map((k) => "<i style=\"width:" + x.parts[k].points + "%;background:" + COLORS[k] + "\"></i>").join("");
            const lowLabel = isSeeker() ? "предварительная оценка" : "мало данных";
            const low = reliable(d) ? "" : '<small class="nv-low">' + lowLabel + '</small>';
            const salary = d.salary ? "обычно " + money(d.salary) : "зарплата неизвестна";
            html += "<li class=\"" + (i === 0 && reliable(d) ? "top" : "") + "\"><div class=\"rank-head\"><input type=\"checkbox\" aria-label=\"Сравнить\" data-city=\"" + escapeHtml(d.city) + "\"" + (state.checked[d.city] ? " checked" : "") + "><span class=\"place\">" + (i + 1) + "</span><b>" + escapeHtml(d.city) + "</b>" + low + "<span class=\"score\">" + Math.round(x.score) + " из 100</span></div>" +
                "<div class=\"nv-stack\">" + stack + "</div><small>" + fitLine(x) + salary + " · " + plural(d.count, "вакансия", "вакансии", "вакансий") +
                (isSeeker() ? "" : " · ≈ " + plural(d.week || 0, "отклик", "отклика", "откликов") + " в неделю на вакансию") +
                (d.remote == null ? "" : " · удалённо " + decimal(d.remote) + "%") +
                (d.preference_count != null ? "<br><b>По условиям работы: " + number(d.preference_count) + " из " + number(d.count) + "</b>" +
                  (state.salary.seeker ? " · Из них с подтверждённой зарплатой от " + money(Math.max(0, state.salary.seeker - state.range.seeker)) +
                  ": " + number(d.preferred_pay.filter(v => v >= state.salary.seeker - state.range.seeker).length) : "") : "") +
                (d.skills_requested ? (d.skill_percent == null ? " · Недостаточно данных о навыках" : " · Есть общий навык в " + d.skill_percent + "% объявлений с тегами (проверено " + d.skill_sample + ")") : "") +
                (d.partial ? " · " + escapeHtml(d.partial_reason || "неполная выдача") : "") + "</small>";
            if (showVacancies) html += '<div class="nv-live-row">' + vacancyLink(d.city) + '</div>';
            html += "</li>";
        });
        $("ranking").innerHTML = html + "</ol>";
        $("ranking").querySelectorAll("input[type=checkbox]").forEach((box) => box.addEventListener("change", () => {
            if (box.checked && selected().length >= 3) { box.checked = false; return; }
            state.checked[box.dataset.city] = box.checked;
            updateCompareButton();
        }));
        updateCompareButton();
    }

    function selected() {
        const cities = byCity();
        return Object.keys(state.checked).filter((c) => state.checked[c] && cities[c]);
    }

    function updateCompareButton() {
        const n = selected().length, button = $("compare-btn");
        button.disabled = n < 2;
        button.textContent = n < 2 ? "Отметьте 2–3 города" : "Сравнить выбранные (" + n + ")";
    }

    function winners(cities, rows) {
        const result = {};
        if (cities.length < 2 || !isRanking()) return result;
        const info = byCity(), weights = effectiveWeights(), direction = TEXT[state.mode].direction;
        Object.keys(weights).filter((k) => weights[k] > 0).forEach((k) => {
            const values = cities.map((c) => info[c][k]);
            if (values.some((v) => v === null || v === undefined)) return;
            const best = direction[k] > 0 ? Math.max(...values) : Math.min(...values);
            if (values.filter((v) => v === best).length === 1) result[k] = cities[values.indexOf(best)];
        });
        const fits = cities.map((c) => rows.find((x) => x.d.city === c).fit);
        if (fits.every(Boolean)) {
            const best = Math.max(...fits.map((f) => f.value));
            if (fits.filter((f) => f.value === best).length === 1) result.salary = cities[fits.findIndex((f) => f.value === best)];
        }
        return result;
    }

    function card(city, win, x) {
        const d = byCity()[city], p = profiles[city] || { famous: [], paid: [] };
        const stat = (key, label, value) => "<div class=\"nv-stat" + (win[key] === city ? " win" : "") + "\"><span>" + label + "</span><b>" + value + "</b></div>";
        let html = "<article class=\"nv-card\"><h3>" + escapeHtml(city) + "</h3><div class=\"nv-stats\">";
        html += stat("salary", "Обычная зарплата", d.salary ? money(d.salary) : "нет данных");
        if (!isSeeker()) html += stat("competition", "Конкуренция за место", competitionWord(d.competition));
        html += stat("count", "Вакансий", number(d.count));
        html += stat("remote", "Удалённо", d.remote == null ? "нет данных" : decimal(d.remote) + "%");
        html += "</div>";
        if (!reliable(d)) html += "<p class=\"nv-low-note\">По этим условиям в городе меньше " + MIN_RELIABLE + " вакансий, цифры приблизительные.</p>";
        if (x) {
            if (x.fit) html += "<p class=\"nv-hint\">" + escapeHtml(fitLine(x).replace(" · ", "")) + "</p>";
            html += "<p class=\"nv-hint\">Подходит под ваши условия на <b>" + Math.round(x.score) + " из 100</b></p>";
        }
        if (!isSeeker() && !$("category").value) {
        html += "<h4>Чаще других ищут</h4><ul>" + (p.famous.length ? p.famous.map((i) => "<li><span>" + escapeHtml(i.category) + "</span><b>" + i.share + "<small>в среднем " + i.average + "</small></b></li>").join("") : "<li>ничего заметного</li>") + "</ul>";
        html += "<h4>Лучше всего платят</h4><ul>" + (p.paid.length ? p.paid.map((i) => "<li><span>" + escapeHtml(i.category) + "</span><b>обычно " + money(i.salary) + "<small>от " + money(i.top) + " у лучших</small></b></li>").join("") : "<li>нет данных</li>") + "</ul>";
        }
        html += "</article>";
        return html;
    }

    function renderCompare() {
        const list = selected(), box = $("compare-box");
        if (list.length < 2 || !state.compareOpen) { box.hidden = true; return; }
        const rows = rating(), win = winners(list, rows);
        renderCityCharts("compare-charts", list.map((city) => byCity()[city]));
        const row = (c) => rows.find((x) => x.d.city === c);
        $("compare-cards").innerHTML = list.map((c) => card(c, win, row(c))).join("");
        const order = list.slice().sort((a, b) => row(b).score - row(a).score), lead = order[0];
        const text = TEXT[state.mode];
        const names = Object.keys(win).filter((k) => win[k] === lead).map((k) => k === "salary" ? "зарплата" : text.labels[k].toLowerCase());
        const gap = row(lead).score - row(order[1]).score;
        $("compare-verdict").innerHTML = "<div class=\"nv-compare-note\"><b>По вашим условиям лучше подходит " + escapeHtml(lead) + "</b>" + (gap < 5 ? "Разница небольшая, города очень близки. " : "") + (names.length ? "Сильнее по пунктам: " + names.join(", ") + "." : "Перевес даёт сочетание показателей.") + "</div>";
        box.hidden = false;
    }

    function renderWeights() {
        const text = TEXT[state.mode], weights = state.weights[state.mode], box = $("weights-grid");
        const keys = Object.keys(weights);
        box.closest(".nv-panel").hidden = !keys.length;
        box.innerHTML = keys.map((k) => "<div class=\"nv-weight\"><label for=\"w-" + k + "\">" + text.labels[k] + " <b id=\"v-" + k + "\">" + weights[k] + " из 10</b></label><input id=\"w-" + k + "\" type=\"range\" style=\"--fill:" + weights[k] * 10 + "%\" min=\"0\" max=\"10\" step=\"1\" value=\"" + weights[k] + "\" data-k=\"" + k + "\"><div class=\"nv-scale\"><span>Неважно</span><span>Очень важно</span></div></div>").join("");
        box.querySelectorAll("input").forEach((input) => input.addEventListener("input", () => {
            weights[input.dataset.k] = Number(input.value);
            input.style.setProperty("--fill", input.value * 10 + "%");
            $("v-" + input.dataset.k).textContent = input.value + " из 10";
            renderRanking();
            renderCompare();
        }));
    }

    function typicalSalary() {
        const values = data.filter(reliable).map((d) => d.salary).filter(Boolean).sort((a, b) => a - b);
        return values.length ? values[Math.floor(values.length / 2)] : null;
    }

    function renderInputs() {
        const ranking = isRanking();
        if (direction) {
            $("navigator-search").dataset.mode = state.mode;
            direction.hidden = $("seeker-feedback").hidden = $("seeker-action").hidden = $("navigator-live-results").hidden = !isSeeker();
            $("category-field").hidden = isSeeker();
            $("rank-results").hidden = isSeeker() && !data.length;
        }
        document.querySelectorAll("[data-rank-only]").forEach((el) => { el.hidden = !ranking; });
        if (!ranking) {
            $("inputs-title").textContent = "Выберите направление";
            return;
        }
        const text = TEXT[state.mode];
        $("inputs-title").textContent = text.inputs;
        $("salary-label").textContent = text.salaryLabel;
        $("range-label").textContent = text.rangeLabel;
        
        $("experience-label").textContent = text.experienceLabel;
        if (state.salary[state.mode] === null) {
            const typical = isSeeker() ? null : typicalSalary();
            state.salary[state.mode] = typical ? Math.round(typical / 5000) * 5000 : 0;
        }
        window.jobPrefs?.mode(isSeeker(), state.salary[state.mode]);
        $("salary").placeholder = isSeeker() ? "Любая" : "";
        $("range").value = String(state.range[state.mode]);
        const citiesWithMedian = data.filter(d => reliable(d) && d.salary);
        const medians = citiesWithMedian.map(d => d.salary);
        const low = Math.round(Math.min(...medians) / 1000) * 1000;
        const high = Math.round(Math.max(...medians) / 1000) * 1000;
        let hint = medians.length ? "Обычно в этих городах от " + money(low) + " до " + money(high) : "";
        if (isSeeker() && medians.length) {
            if (medians.length === 1) {
                const city = citiesWithMedian[0];
                hint = "Медиана · " + city.city + " · " + money(city.salary);
            } else {
                hint = low === high ? "Медианы по городам около " + money(low)
                    : "Медианы по городам от " + money(low) + " до " + money(high);
            }
        }
        $("salary-hint").textContent = hint;
    }

    function fillCitySelects() {
        const sorted = data.slice().sort((x, y) => y.count - x.count);
        const a = $("city-a"), b = $("city-b"), keepA = a.value || params.get("a"), keepB = b.value || params.get("b");
        const options = sorted.map((d) => "<option>" + escapeHtml(d.city) + "</option>").join("");
        a.innerHTML = options;
        b.innerHTML = "<option value=\"\">Без сравнения</option>" + options;
        const info = byCity();
        if (keepA && info[keepA]) a.value = keepA;
        b.value = keepB && info[keepB] && keepB !== a.value ? keepB : "";
    }

    function overviewCard(city) {
        const d = byCity()[city];
        const profile = profiles[city] || { paid: [] };
        const stat = (title, value) =>
            '<div><dt>' + title + '</dt><dd>' + value + '</dd></div>';
        const dates = d.snapshot_start
            ? d.snapshot_start + (d.snapshot_end !== d.snapshot_start ? ' — ' + d.snapshot_end : '')
            : 'не указан';
        const overview = d.overview || {};
        const demand = overview.demand || [];
        const demandList = demand.length
            ? '<div class="city-pay-scroll" role="region" aria-label="Кого ищут работодатели" tabindex="0">' +
                '<table class="city-pay-table city-demand-table"><thead><tr><th scope="col">Сфера и должности</th>' +
                '<th scope="col">Вакансий</th><th scope="col">Доля</th></tr></thead><tbody>' +
                demand.map((item) => '<tr><th scope="row"><span class="city-demand-sphere">' +
                    escapeHtml(item.category) + '</span><span class="city-example-label">Самые распространённые должности</span>' +
                    '<span class="city-demand-examples">' + item.examples.map(escapeHtml).join(' · ') +
                    '</span></th><td>' + number(item.count) + '</td><td>' + percent(item.share) + '</td></tr>'
                ).join('') + '</tbody></table></div>'
            : '<p>По выбранному городу нет данных.</p>';
        const breakdown = (items) => items.map((item) =>
            '<li><div><span>' + escapeHtml(item.label) + '</span><strong>' + percent(item.share) + '</strong></div>' +
            '<div class="city-breakdown-track" aria-hidden="true"><i style="width:' + item.share + '%"></i></div>' +
            '<small>' + plural(item.count, 'вакансия', 'вакансии', 'вакансий') + '</small></li>'
        ).join('');
        const experience = (overview.experience || []).filter((item) => item.count || item.label !== 'Не указан');
        const conditions = '<div class="city-conditions"><section class="city-report-section"><h4>Какой опыт нужен</h4>' +
            '<ul class="city-breakdown">' + breakdown(experience) + '</ul></section>' +
            '<section class="city-report-section"><h4>Форматы работы</h4><ul class="city-breakdown">' +
            breakdown(overview.formats || []) + '</ul>' +
            (overview.formats_overlap ? '<p class="city-format-note">В одной вакансии может быть несколько форматов.</p>' : '') +
            '</section></div>';
        const highestPaid = profile.highest_paid || [];
        const paid = highestPaid.length
            ? '<div class="city-pay-scroll" role="region" aria-label="Средние зарплаты по областям" tabindex="0">' +
                '<table class="city-pay-table"><thead><tr><th scope="col">Область</th>' +
                '<th scope="col">Средняя зарплата, ₽/мес.</th><th scope="col">Предложений</th></tr></thead><tbody>' +
                highestPaid.map((item) => '<tr><th scope="row">' + escapeHtml(item.category) +
                '</th><td>' + money(item.mean_salary) + '</td><td>' + number(item.salary_count) + '</td></tr>').join('') +
                '</tbody></table></div>'
            : '<p>Недостаточно данных о зарплатах.</p>';
        return '<article class="city-report"><header><h3>' + escapeHtml(city) +
            '</h3><span>Анализ рынка труда</span></header><dl class="city-report-metrics">' +
            stat('Обычная зарплата', d.salary == null ? 'Нет данных' : money(d.salary)) +
            stat('Конкуренция за место', competitionWord(d.competition)) +
            stat('Удалённая работа', percent(d.remote)) +
            '</dl>' +
            '<section class="city-report-section city-pay-section"><h4>Самые высокооплачиваемые области города</h4>' + paid + '</section>' +
            '<section class="city-report-section city-demand-section"><h4>Кого ищут работодатели</h4>' +
            demandList + '</section>' + conditions +
            (!reliable(d) ? '<p class="nv-low-note">По выбранным условиям меньше 30 вакансий. Оценки приблизительные.</p>' : '') +
            '<footer class="city-report-source">Проанализировано ' +
            plural(d.count, 'вакансия', 'вакансии', 'вакансий') + ' hh.ru' +
            ($('category').value ? ' · ' + escapeHtml($('category').value) : '') +
            '<br>Даты снимков данных: ' + dates + '</footer></article>';
    }

    function renderCityCharts(target, cities) {
        const container = $(target);
        container.hidden = cities.length === 0;
        const metrics = [
            { key: "count", title: "Количество вакансий", format: number },
            { key: "salary", title: "Медианная зарплата, ₽/мес.", format: money }
        ];
        container.innerHTML = cities.length ? metrics.map((metric) => {
            const values = cities.map((city) => city[metric.key]).filter((value) =>
                typeof value === "number" && Number.isFinite(value) && value >= 0);
            const maximum = Math.max(1, ...values);
            const bars = cities.map((city) => {
                const value = city[metric.key];
                const known = typeof value === "number" && Number.isFinite(value) && value >= 0;
                const width = known ? 100 * value / maximum : 0;
                const small = !reliable(city) ||
                    (metric.key === "salary" && city.salary_count < MIN_RELIABLE);
                const hint = city.city + ' · ' + (known ? metric.format(value) : 'Нет данных') +
                    (metric.key === 'salary' ? ' · Зарплат в выборке: ' + number(city.salary_count || 0) : ' вакансий');
                return '<li class="wm-chart-row" title="' + escapeHtml(hint) + '"><div class="wm-chart-label"><span>' +
                    escapeHtml(city.city) + (small ? '<small>Мало данных</small>' : '') +
                    '</span><strong>' + (known ? metric.format(value) : 'Нет данных') +
                    '</strong></div><div class="wm-chart-track" aria-hidden="true" style="--bar:' +
                    width + '%"><i></i></div></li>';
            }).join("");
            return '<figure class="wm-chart wm-chart-' + metric.key + '"><figcaption>' +
                metric.title + '</figcaption><p class="wm-chart-note">Источник · ' + (target === "compare-charts" && isSeeker() && metric.key === "count" ? "hh.ru и SuperJob" : "hh.ru") + ' · по текущим фильтрам</p>' +
                '<ul class="wm-chart-list">' + bars + '</ul></figure>';
        }).join("") : "";
    }
    function renderOverview() {
        const a = $("city-a").value, b = $("city-b").value;
        const list = a ? (b && b !== a ? [a, b] : [a]) : [];
        renderCityCharts("overview-charts", list.length > 1 ? list.map((city) => byCity()[city]) : []);
        $("overview-cards").innerHTML = list.length ? list.map(overviewCard).join("") : "<p class=\"nv-hint\">Нет вакансий по этим условиям.</p>";
    }

    function renderProfession() {
        const category = $("category").value;
        $("prof-title").textContent = category || "Выберите профессию или сферу";
        $("prof-method").hidden = !category;
        $("prof-source").textContent = "";
        renderCityCharts("profession-charts", category ? data : []);
        if (!category) {
            $("prof-note").textContent = "Сравните спрос и зарплаты в разных городах по выбранному направлению.";
            $("prof-insights").innerHTML = "";
            $("prof-table").innerHTML = "";
            document.querySelector(".profession-results").hidden = true;
            return;
        }
        document.querySelector(".profession-results").hidden = false;
        $("prof-note").textContent = "Где это направление занимает большую долю рынка и какую зарплату предлагают работодатели.";
        const rows = data.slice().sort((x, y) => Number(reliable(y)) - Number(reliable(x)) || y.share - x.share);
        const known = data.filter((d) => reliable(d));
        const paid = known.filter((d) => d.salary != null && d.salary_count >= MIN_RELIABLE).sort((a,b) => b.salary - a.salary)[0];
        const first = rows.find(reliable);
        const insight = (label, city, detail) => '<li><span>' + label + '</span><strong>' + escapeHtml(city) + '</strong><p>' + detail + '</p></li>';
        const insights = [];
        if (first) insights.push(insight('Самая высокая доля вакансий', first.city,
            '<b>' + percent(first.share) + '</b> вакансий города относятся к выбранной сфере.'));
        if (paid) insights.push(insight('Самая высокая обычная зарплата', paid.city,
            '<b>' + money(paid.salary) + '</b> в месяц.'));
        $("prof-insights").innerHTML = insights.join("");
        let html = '<caption class="sr-only">Спрос и зарплаты в выбранной сфере по городам</caption><thead><tr><th scope="col">Город</th><th scope="col">Вакансий<br><small>в выбранной сфере</small></th><th scope="col">Доля в городе<br><small>от всех вакансий города</small></th><th scope="col">Обычная зарплата<br><small>₽ в месяц</small></th><th scope="col">Удалённо<br><small>доля вакансий сферы</small></th></tr></thead><tbody>';
        const maxShare = Math.max(...rows.map((d) => d.share), 1);
        rows.forEach((d) => {
            html += '<tr><th scope="row">' + escapeHtml(d.city) + (!reliable(d) ? '<small class="profession-low">Мало данных</small>' : '') + '</th><td>' + number(d.count) + '</td><td><span class="profession-share">' + percent(d.share) + '</span><div class="profession-share-track" aria-hidden="true"><i style="width:' + (d.share / maxShare * 100) + '%"></i></div></td><td>' + (d.salary != null ? money(d.salary) : 'Нет данных') + '</td><td>' + percent(d.remote) + '</td></tr>';
        });
        $("prof-table").innerHTML = html + '</tbody>';
        const starts = data.map(d => d.snapshot_start).filter(Boolean).sort((a,b) => a.split('.').reverse().join('').localeCompare(b.split('.').reverse().join('')));
        const ends = data.map(d => d.snapshot_end).filter(Boolean).sort((a,b) => a.split('.').reverse().join('').localeCompare(b.split('.').reverse().join('')));
        $("prof-source").textContent = 'Проанализировано ' + plural(data.reduce((n,d) => n+d.count,0), 'вакансия', 'вакансии', 'вакансий') + ' hh.ru' + (starts.length ? ' · Даты снимков: ' + starts[0] + ' — ' + ends[ends.length-1] : '') + '. Города с менее чем 30 вакансиями показаны в конце; их оценки приблизительны.';
    }

    function setView(view) {
        state.view = view;
        $("category").closest("section").hidden = view === "city";
        $("overview-box").closest("main").classList.toggle("city-analysis-page", view === "city");
        $("overview-box").closest("main").classList.add("market-analysis-page");
        $("overview-box").closest("main").classList.toggle("profession-analysis-page", view === "profession");
        document.querySelectorAll("#views button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
        $("prof-box").hidden = view !== "profession";
        $("city-box").hidden = view !== "city";
        fillCitySelects();
        if (view === "profession") renderProfession(); else renderOverview();
    }

    function render() {
        $("overview-box").closest("main").classList.toggle("city-selection-page", isRanking());
        $("category").closest("section").hidden = state.mode === "overview" && state.view === "city";
        if (state.mode !== "overview") $("overview-box").closest("main").classList.remove("city-analysis-page");
        document.querySelectorAll("#modes button").forEach((b) => b.classList.toggle("active", b.dataset.mode === state.mode));
        $("overview-box").hidden = isRanking();
        $("rank-box").hidden = !isRanking();
        renderInputs();
        if (isRanking()) {
            renderWeights();
            renderRanking();
            renderCompare();
        } else {
            setView(state.view);
        }
    }

    function remember() {
        if (direction && isSeeker()) {
            history.replaceState(null, "", location.pathname);
            return;
        }
        const query = new URLSearchParams();
        if ($("category").value) query.set("category", $("category").value);
        query.set("mode", state.mode);
        if (isRanking() && state.experience) query.set("experience", state.experience);
        if (!isRanking()) {
            query.set("view", state.view);
            if ($("city-a").value) query.set("a", $("city-a").value);
            if ($("city-b").value) query.set("b", $("city-b").value);
        }
        history.replaceState(null, "", "?" + query.toString());
    }

    /* Загрузить показатели городов под выбранные профессию и опыт, не теряя настройки. */
    async function reload() {
        pendingDataset?.abort();
        const controller = new AbortController();
        pendingDataset = controller;
        const query = new URLSearchParams();
        if ($("category").value) query.set("category", $("category").value);
        if (isRanking() && state.experience) query.set("experience", state.experience);
        try {
            const response = await fetch("/navigator/data?" + query.toString(), { signal: controller.signal, headers: { Accept: "application/json" } });
            if (!response.ok || response.redirected) throw new Error("Нет ответа");
            const rows = await response.json();
            if (controller.signal.aborted) return;
            if (direction) saved.business.rows = rows;
            if (!state.edited.business) state.salary.business = null;
            if (isSeeker()) return;
            data = rows;
        } catch (error) {
            if (controller.signal.aborted || isSeeker()) return;
            location.reload();
            return;
        }
        render();
        remember();
    }

    $("modes").addEventListener("click", (e) => {
        const button = e.target.closest("button");
        if (!button || button.dataset.mode === state.mode) return;
        saved[state.mode].experience = state.experience;
        state.mode = button.dataset.mode;
        state.compareOpen = false;
        state.checked = {};
        state.experience = saved[state.mode].experience;
        $("experience").value = state.experience;
        data = saved[state.mode].rows;
        render();
        remember();
    });
    $("views").addEventListener("click", (e) => {
        const button = e.target.closest("button");
        if (!button) return;
        if (button.dataset.view === "city" && $("category").value) {
            state.view = "city";
            $("category").value = "";
            reload();
        } else {
            setView(button.dataset.view);
            remember();
        }
    });
    $("job-prefs")?.addEventListener("preferenceschange", () => {
        if (isSeeker()) renderWeights();
    });
    direction?.addEventListener("direction:reset", () => {
        saved.seeker.rows = [];
        if (!isSeeker()) return;
        data = [];
        state.checked = {};
        state.compareOpen = false;
        $("rank-results").hidden = true;
        $("salary-hint").textContent = "";
    });
    direction?.addEventListener("direction:results", event => {
        saved.seeker.rows = event.detail;
        if (!isSeeker()) return;
        data = event.detail;
        render();
    });
    $("category").addEventListener("change", reload);
    $("experience").addEventListener("change", () => {
        state.experience = $("experience").value;
        if (!isSeeker()) reload();
    });
    $("salary").addEventListener("input", () => {
        state.edited[state.mode] = true;
        state.salary[state.mode] = Number($("salary").value.replace(/\s/g, "")) || 0;
        renderRanking();
        renderCompare();
    });
    $("range").addEventListener("change", () => {
        state.range[state.mode] = Number($("range").value);
        renderRanking();
        renderCompare();
    });
    $("city-a").addEventListener("change", () => {
        if ($("city-b").value === $("city-a").value) $("city-b").value = "";
        renderOverview();
        remember();
    });
    $("city-b").addEventListener("change", () => { renderOverview(); remember(); });
    $("compare-btn").addEventListener("click", () => {
        state.compareOpen = true;
        renderCompare();
        $("compare-box").scrollIntoView({ behavior: "smooth" });
    });
    if (state.mode === "overview" && state.view === "city" && ($("category").value || state.experience)) {
        $("category").value = "";
        reload();
    } else {
        render();
    }
})();
