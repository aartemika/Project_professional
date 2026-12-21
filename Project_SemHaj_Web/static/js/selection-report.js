(() => {
    const byId = id => document.getElementById(id);
    const all = (root, selector) => Array.from(root.querySelectorAll(selector));
    const selected = select => select.selectedOptions[0]?.textContent.trim();
    const text = node => node?.textContent.replace(/\s+/g, " ").trim() || "";
    const join = parts => parts.filter(Boolean).join(" · ");

    function teamReport() {
        const form = byId("hire-form");
        const roles = all(form, ".hire-role").map(row => {
            const value = selector => row.querySelector(selector).value;
            const offer = value(".hire-offer");
            return join([value(".hire-query") + " × " + value(".hire-qty"),
                "Опыт — " + selected(row.querySelector(".hire-exp")), all(row, ".hire-skill-tags button").map(btn => text(btn).replace(/ ×$/, "")).join(", "),
                offer && "Оклад " + Number(offer.replace(/\s/g, "")).toLocaleString("ru") + " ₽"]);
        });
        const sections = [["План найма", ...roles,
            "Формат — " + selected(form.elements.format) + " · Занятость — " + selected(form.elements.employment)],
            ["Вывод", ...byId("hire-summary").overview.lines, "Сортировка — " + selected(byId("hire-sort")), text(byId("hire-status"))].filter(Boolean)];
        for (const card of all(byId("hire-list"), ".hire-card")) {
            const summary = card.querySelector("summary");
            const metrics = all(summary, ":scope > div:not(.hire-name)").map(metric =>
                text(metric.querySelector("small")) + " — " + text(metric.querySelector("strong")));
            const rank = text(summary.querySelector(".hire-name > span"));
            const title = (rank ? rank + ". " : "") + text(summary.querySelector(".hire-name > div"));
            const lines = [title, join(metrics), text(summary.querySelector(".hire-price small:last-child")), ...all(card, ":scope > .hire-insight > *").map(text)];
            for (const role of all(card, ".hire-detail")) {
                lines.push(join([text(role.querySelector("h3")), ...all(role, ".hire-metrics > div").map(metric =>
                    text(metric.querySelector("small")) + " — " + text(metric.querySelector("strong")))]));
                lines.push(...all(role, ":scope > p, :scope > small").map(text));
                for (const link of all(role, ".hire-examples a").slice(0, 3)) {
                    lines.push(join([text(link).replace(/ ↗$/, ""), text(link.nextElementSibling)]));
                }
            }
            sections.push(lines.filter(Boolean));
        }
        sections.push(["Как читать расчёт", ...all(byId("hire-results"), ".hire-method p").map(text)]);
        return {mode: "team", sections, cities: byId("hire-summary").overview.cities};
    }

    function rankingReport() {
        const seeker = !byId("direction-form").hidden;
        const inputs = [seeker ? byId("direction-query").value : selected(byId("category")),
            "Опыт — " + selected(byId("experience"))];
        if (byId("salary").value) inputs.push("Желаемая зарплата" + " — " + byId("salary").value +
            " ₽ · Допуск " + selected(byId("range")));
        if (seeker) {
            const preferences = new FormData();
            window.jobPrefs.append(preferences);
            inputs.push(join(all(byId("direction-tags"), "strong").map(text).map((value, i) =>
                (i ? "Отрасль — " : "Профессия — ") + value)));
            for (const group of all(byId("job-prefs"), ".pref-row")) {
                const choices = all(group, "button[aria-pressed=true]").filter(b => b.value).map(text);
                if (choices.length) inputs.push(group.getAttribute("aria-label") + ": " + choices.join(", "));
            }
            if (preferences.has("hours")) inputs.push("Рабочий день: " + preferences.getAll("hours").join(" или "));
            if (preferences.has("education")) inputs.push("Образование: " + selected(byId("pref-edu")));
            if (preferences.has("skill")) inputs.push("Навыки: " + preferences.getAll("skill").join(", "));
        }
        inputs.push(...all(byId("weights-grid"), "label").map(text));
        const verdict = byId("verdict");
        const explanation = all(verdict, ".nv-verdict-city b, li, .nv-verdict-note, .nv-verdict-plain").map(node => node.closest(".nv-reasons")
            ? join([...node.querySelectorAll("strong,span,small")].map(el => text(el.firstChild)))
            : node.closest(".nv-factor-details") ? join([...node.children].map(text)) : text(node));
        if (seeker && explanation.length && verdict.querySelector(".nv-ring b")) {
            explanation[0] += " · " + text(verdict.querySelector(".nv-ring b")) + " из 100";
        }
        const sections = [["Параметры подбора", ...inputs.filter(Boolean)]];
        if (seeker && !verdict.querySelector(".nv-ring") && explanation.length) {
            explanation.unshift(text(verdict.querySelector(".nv-verdict-city span")));
        }
        if (explanation.length) sections.push(["Вывод", ...explanation]);
        const ranking = byId("ranking");
        const rankedCities = [];
        for (const [index, row] of all(ranking, ".rank > li").entries()) {
            if (seeker) {
                rankedCities.push({
                    city: text(row.querySelector(".rank-head b")),
                    score: text(row.querySelector(".score")),
                    note: join([text(row.querySelector(".nv-low")), text(row.querySelector(".city-empty"))]),
                    metrics: all(row, ".city-tile").map(tile =>
                        ["strong", "span", "small"].map(selector => text(tile.querySelector(selector)))),
                });
                continue;
            }
            const details = row.querySelector(":scope > small").cloneNode(true);
            details.querySelectorAll("br").forEach(br => br.replaceWith(" · "));
            sections.push([(index + 1) + ". " + text(row.querySelector(".rank-head b")) +
                "    /    " + text(row.querySelector(".score")), join([text(row.querySelector(".nv-low")), text(details)])]);
        }
        if (!byId("compare-box").hidden) {
            sections.push(["Сравнение городов", 
                text(byId("compare-verdict"))]);
        }
        if (seeker && !byId("seeker-recommendations").hidden) {
            const options = all(byId("seeker-suggestions"), ".seeker-suggestion").map(row =>
                join(all(row, ":scope > p, :scope > small, :scope > strong").map(text)));
            if (options.length) sections.push(["Варианты расширения поиска", ...options]);
        }
        const notices = all(ranking, ":scope > .nv-hint").map(text);
        if (seeker) {
            if (!rankedCities.length && notices.length) sections.push(["Результаты", ...notices]);
            return {mode: "seeker", sections, rankedCities};
        }
        sections.push(["Как читать оценку", ...notices, text(byId("how-text"))]);
        return {mode: "archive", sections};
    }

    for (const button of document.querySelectorAll(".selection-download")) {
        const team = Boolean(button.closest("#hire-results"));
        const status = button.previousElementSibling;
        const busy = () => team && byId("hire-run").disabled;
        if (team) {
            const update = () => {
                if (button.dataset.saving === "yes") return;
                button.disabled = busy();
                status.textContent = busy() ? "Отчёт будет доступен после проверки всех городов" : "";
            };
            new MutationObserver(update).observe(byId("hire-run"), {attributes: true, attributeFilter: ["disabled"]});
            update();
        }
        button.onclick = async () => {
            if (busy()) return;
            button.disabled = true;
            button.dataset.saving = "yes";
            status.textContent = "Готовим отчёт…";
            try {
                const report = team ? teamReport() : rankingReport();
                if (report.mode !== "seeker") {
                    report.charts = byId(team ? "team-summary" : "job-summary")?.charts || [];
                }
                const body = new FormData();
                body.set("csrf_token", document.querySelector("#direction-form [name=csrf_token]").value);
                body.set("snapshot", JSON.stringify(report));
                const response = await fetch(button.dataset.url, {method: "POST", body});
                if (!response.ok || !response.headers.get("content-type")?.includes("application/pdf")) throw new Error();
                const link = document.createElement("a");
                link.href = URL.createObjectURL(await response.blob());
                link.download = "WorkMetr-" + report.mode + "-" + new Date().toLocaleDateString("sv-SE") + ".pdf";
                document.body.append(link);
                link.click();
                link.remove();
                setTimeout(() => URL.revokeObjectURL(link.href), 60000);
                status.textContent = "";
            } catch {
                status.textContent = "Не удалось скачать отчёт. Повторите попытку.";
            } finally {
                button.dataset.saving = "";
                button.disabled = busy();
            }
        };
    }
})();
