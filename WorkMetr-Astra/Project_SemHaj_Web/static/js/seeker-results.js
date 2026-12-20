var seekerResults = (() => {
    const pct = n => (100 * n).toLocaleString("ru", {maximumFractionDigits: 1}) + "%";
    const money = n => n.toLocaleString("ru") + " ₽";

    function highlights(row, rows, salary) {
        const {d, parts, fit} = row;
        const count = d.preference_count ?? d.count;
        const known = d.count - (d.unknown ?? 0);
        const metrics = [];
        function add(key, value, label, detail, statistic, sample) {
            const peers = rows.filter(other => other !== row).map(statistic).filter(Number.isFinite);
            const current = statistic(row);
            const advantage = peers.length ? peers.filter(v => v < current).length / peers.length : 0;
            const points = parts[key]?.points || 0;
            // Только порядок плиток. При равном вкладе учитываем преимущество перед другими городами.
            const priority = points * (1 + advantage) + advantage * Math.min(1, sample / 10);
            metrics.push({key, value, label, detail, priority});
        }
        if (parts.preferences && known >= 5) {
            add("preferences", pct(parts.preferences.v), "Подходят по условиям",
                count + " из " + known + " проверенных", x => x.parts.preferences?.v, known);
        }
        if (fit) {
            add("salary", pct(fit.full / fit.n), "От " + money(salary) + " на руки",
                fit.full + " из " + fit.n + " с известной оплатой", x => x.fit ? x.fit.full / x.fit.n : null, fit.n);
        }
        if (parts.skills) {
            add("skills", pct(parts.skills.v), "Есть общий навык",
                d.skill_hits + " из " + d.skill_sample + " с перечнем навыков", x => x.parts.skills?.v, d.skill_sample);
        }
        if (d.preference_count == null || known > 0) {
            add("count", count.toLocaleString("ru"), d.preference_count == null ? "Вакансий по запросу" : "Подходят по условиям",
                d.preference_count == null ? "В полученной выборке" : "Из " + known + " проверенных",
                x => x.d.preference_count ?? x.d.count, known);
        }
        if (d.salary && d.salary_count >= 5) {
            add("median", money(d.salary), "Медиана по городу",
                "Справочно · " + d.salary_count + " сумм на руки", x => x.d.salary, d.salary_count);
        }
        metrics.sort((a,b) => b.priority - a.priority);
        const unique = [];
        for (const metric of metrics) {
            if (["preferences","count"].includes(metric.key) &&
                unique.some(m => ["preferences","count"].includes(m.key))) continue;
            unique.push(metric);
        }
        if (!unique.length) return '<p class="city-empty">Условия работы пока не удалось проверить.</p>';
        return '<div class="city-tiles">' + unique.slice(0,3).map(m =>
            '<div class="city-tile metric-' + m.key + '"><strong>' + m.value + '</strong><span>' +
            m.label + '</span><small>' + m.detail + '</small></div>').join("") + '</div>';
    }

    function evaluateOpening(data, salary, tolerance) {
        const pay = data.pay ? Number(data.pay) : null;
        const full = salary > 0 && pay != null && pay >= salary;
        const close = salary > 0 && pay != null && !full && pay >= salary - tolerance;
        const workOK = !data.work || data.work === "yes";
        const skillOK = !data.skill || data.skill === "yes";
        const best = workOK && skillOK && (!salary || full || close);
        const labels = [];
        if (data.work) labels.push(workOK ? "Условия подходят" : "Нет подтверждения всех условий");
        if (salary) labels.push(full ? "Зарплата не ниже желаемой" : close ? "В пределах допуска" :
            pay == null ? "Нет месячной суммы на руки" : "Ниже вашей суммы");
        if (data.skill) labels.push(data.skill === "yes" ? "Есть общий навык" :
            data.skill === "no" ? "Нет общих навыков в списке" : "Навыки не указаны");
        const points = (data.work === "yes" ? 55 : 0) + (full ? 30 : close ? 15 : 0) +
            (data.skill === "yes" ? 10 : 0);
        return {best, points, pay, label: labels.join(" · ")};
    }

    function sortOpenings(panel, salary, tolerance) {
        const list = panel.querySelector("ul");
        const signature = salary + "/" + tolerance;
        if (!list || panel.dataset.sorted === signature) return;
        const entries = Array.from(list.querySelectorAll("li[data-order]"), item => ({
            item, ...evaluateOpening(item.dataset, salary, tolerance)
        }));
        if (!entries.length) return;
        entries.sort((a,b) => Number(b.best) - Number(a.best) || b.points - a.points ||
            Number(b.pay != null) - Number(a.pay != null) || a.item.dataset.order - b.item.dataset.order);
        const fragment = document.createDocumentFragment();
        let group;
        for (const entry of entries) {
            const {item, label, best} = entry;
            if (group !== best) {
                const header = document.createElement("li");
                header.className = "opening-group";
                header.textContent = best ? (label ? "Подходят по выбранным параметрам" : "Вакансии по запросу") :
                    group === undefined ? "Вакансии без полного совпадения" : "Остальные вакансии";
                fragment.append(header);
                group = best;
            }
            item.classList.toggle("opening-match", best && Boolean(label));
            item.querySelector(".opening-fit").textContent = label;
            fragment.append(item);
        }
        list.replaceChildren(fragment);
        list.scrollTop = 0;
        panel.dataset.sorted = signature;
    }

    const method = `<p>Оценка до 100 баллов помогает сравнить города по вашему запросу. Она не показывает вероятность трудоустройства.</p>
        <dl>
        <dt>55% · Условия работы</dt> <dd>Как часто подходят все выбранные условия. Внутри одной группы достаточно одного из выбранных вариантов.</dd>
        <dt>30% · Зарплата</dt> <dd>Оплата от желаемой суммы даёт полный вклад. Если она немного ниже, но в пределах допуска, засчитываем половину. Ещё ниже - ноль.</dd>
        <dt>10% · Навыки</dt> <dd>В какой доле объявлений с перечнем навыков встречается хотя бы один ваш навык.</dd>
        <dt>5% · Выбор вакансий</dt> <dd>Чем больше подходящих предложений, тем шире выбор. Каждое следующее прибавляет всё меньше, поэтому по числу вакансий лидер может уступать по баллам.</dd>
        </dl><p>Зарплату и навыки проверяем среди вакансий, которые подходят по условиям работы. Для зарплаты и навыков нужно хотя бы по пять известных значений. У зарплатной вилки берём середину, у односторонней - указанную сумму. Вес пропущенных показателей распределяется между остальными. Если известен только размер выборки, можно получить до 5 баллов.</p>
        <p>На маленькой выборке один ответ сильно меняет результат, поэтому мы снижаем оценку. При менее чем 10 наблюдениях она предварительная. Сначала считаем объявления с проверяемыми условиями. Если условий нет, берём число известных зарплат, затем объявлений с навыками или всю выборку.</p>`;
    return {highlights, evaluateOpening, sortOpenings, method};
})();
