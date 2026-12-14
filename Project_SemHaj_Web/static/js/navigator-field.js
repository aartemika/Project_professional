(() => {
    const byId = id => document.getElementById(id);
    const form = byId("direction-form");
    const query = byId("direction-query");
    const options = JSON.parse(byId("directions").textContent);
    const status = byId("direction-status");
    const tags = byId("direction-tags");
    const choices = byId("direction-choices");
    const editor = byId("direction-editor");
    const filter = editor.querySelector("input");
    const list = editor.querySelector("div");
    const submit = byId("seeker-action").querySelector("button");
    const resultStatus = byId("search-status");
    let values = { job: "", sector: "" };
    let activeKind;
    let timer;
    let parsing;
    let searching;
    let ready = false;
    let completed = "";
    let completedAt = 0;
    let snapshot = "";
    let suggesting;
    let undo;
    let suggestionTimer;
    const loader = byId("seeker-loading");
    const retry = byId("seeker-retry");
    const undoButton = byId("seeker-undo");
    const suggestionBox = byId("seeker-recommendations");
    const salary = byId("salary");
    const tolerance = byId("range");
    const output = byId("navigator-live-results");
    const ranking = byId("rank-results");
    const number = new Intl.NumberFormat("ru");
    const rubles = value => number.format(value) + " ₽";

    function showStatus(message) {
        resultStatus.textContent = message;
        resultStatus.hidden = !message;
    }

    function clearSuggestions() {
        clearTimeout(suggestionTimer);
        suggesting?.abort();
        suggestionBox.hidden = true;
    }

    function setUndo(change) {
        undo = change;
        undoButton.hidden = !change;
    }

    function apply(change, value) {
        if (change.kind === "sector") {
            applyChoice({ ...values, sector: value });
        } else {
            const field = change.kind === "salary" ? salary : tolerance;
            field.value = value;
            field.dispatchEvent(new Event(change.kind === "salary" ? "input" : "change"));
        }
    }

    function renderSuggestions(items, limited) {
        const container = byId("seeker-suggestions");
        container.replaceChildren();
        suggestionBox.hidden = !items.length;
        if (!items.length) return;
        const alternatives = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Другие варианты";
        alternatives.append(summary);
        items.forEach((item, index) => {
            const row = document.createElement("div");
            row.className = "seeker-suggestion";
            const text = document.createElement("p");
            const label = { salary: "Ожидаемая зарплата", tolerance: "Допуск", sector: "Отрасль" }[item.kind];
            const current = item.kind === "sector" ? options.sector[item.current] : rubles(item.current);
            const proposed = item.kind === "sector" ? "Любая" : rubles(item.proposed);
            text.textContent = label + " · " + current + " → " + proposed;
            const metrics = document.createElement("small");
            metrics.textContent = number.format(item.before) + " → " + number.format(item.after) + " объявлений";
            const gain = document.createElement("strong");
            gain.textContent = "+" + number.format(item.gain) + (item.percent !== null && item.before >= 5
                ? " (" + number.format(item.percent) + "%)" : "");
            const button = document.createElement("button");
            button.type = "button";
            button.className = "btn btn-primary";
            button.textContent = { salary: "Снизить ожидание", tolerance: "Увеличить допуск", sector: "Снять отрасль" }[item.kind];
            button.onclick = () => {
                const previous = snapshot;
                const originalQuery = query.value;
                apply(item, item.proposed);
                setUndo({ ...item, snapshot: previous, originalQuery });
                search({ reuse: previous });
            };
            row.append(text, metrics, gain, button);
            (index ? alternatives : container).append(row);
        });
        if (items.length > 1) container.append(alternatives);
        byId("seeker-recommendations-note").textContent =
            (salary.valueAsNumber > 0 ? "Считаем объявления с известной месячной зарплатой на руки в рублях от нижней границы допуска. " : "") +
            (limited ? "Расчёт по доступной части выдачи. " : "Расчёт по проверенной выдаче. ") +
            "Совпадения между площадками исключаются по признакам объявления, возможны остаточные повторы.";
    }

    async function suggest(token, limited) {
        if (!token || form.hidden) return;
        clearSuggestions();
        const controller = new AbortController();
        suggesting = controller;
        const body = new FormData(form);
        body.set("snapshot", token);
        body.set("salary", String(Math.ceil(salary.valueAsNumber || 0)));
        body.set("tolerance", tolerance.value);
        const loadItems = async () => {
            const response = await fetch(form.dataset.recommend, { method: "POST", body, signal: controller.signal });
            if (!response.ok) throw new Error();
            return (await response.json()).items;
        };
        try {
            const items = await loadItems();
            if (controller.signal.aborted) return;
            renderSuggestions(items, limited);
            if (values.job && values.sector) {
                body.set("industry", "1");
                const alternative = await loadItems();
                if (!controller.signal.aborted) renderSuggestions([...items, ...alternative], limited);
            }
        } catch {
            // Основной рейтинг и уже полученные рекомендации остаются доступны.
        }
    }

    function settingsChanged() {
        if (form.hidden) return;
        clearSuggestions();
        if (undo && undo.kind !== "sector") {
            const field = undo.kind === "salary" ? salary : tolerance;
            if (Number(field.value) !== undo.proposed) setUndo(null);
        }
        if (snapshot && !searching) suggestionTimer = setTimeout(() => suggest(snapshot, lastLimited), 300);
    }

    let lastLimited = false;
    salary.addEventListener("input", settingsChanged);
    tolerance.addEventListener("change", settingsChanged);
    byId("modes").addEventListener("click", event => {
        if (event.target.closest("[data-mode=business]")) clearSuggestions();
        if (event.target.closest("[data-mode=seeker]")) {
            queueMicrotask(() => {
                if (!form.hidden && !searching && snapshot && suggestionBox.hidden) suggest(snapshot, lastLimited);
            });
        }
    });
    undoButton.onclick = () => {
        const change = undo;
        if (!change) return;
        setUndo(null);
        apply(change, change.current);
        if (change.kind === "sector") query.value = change.originalQuery;
        search({ reuse: change.snapshot });
    };
    retry.onclick = () => search({ force: true });

    function closeEditor() {
        editor.hidden = true;
        tags.querySelectorAll("[data-kind]").forEach(button => button.setAttribute("aria-expanded", "false"));
    }

    function invalidate() {
        searching?.abort();
        searching = null;
        completed = "";
        snapshot = "";
        clearSuggestions();
        setUndo(null);
        showStatus("");
        loader.hidden = retry.hidden = true;
        ranking.removeAttribute("aria-busy");
        byId("navigator-live-results").replaceChildren();
        form.dispatchEvent(new CustomEvent("direction:reset"));
        submit.disabled = false;
    }

    function updateTags() {
        for (const kind of ["job", "sector"]) {
            tags.querySelector("[data-kind=" + kind + "] strong").textContent = options[kind][values[kind]] || "Любая";
            tags.querySelector("[data-clear=" + kind + "]").hidden = !values[kind];
        }
    }

    function applyChoice(choice) {
        clearTimeout(timer);
        parsing?.abort();
        parsing = null;
        invalidate();
        values = { job: choice.job, sector: choice.sector };
        query.value = [options.job[values.job], options.sector[values.sector]].filter(Boolean).join(" · ");
        ready = Boolean(query.value);
        choices.replaceChildren();
        status.textContent = ready ? "" : "Укажите профессию, отрасль деятельности или оба параметра";
        updateTags();
        closeEditor();
    }

    function showOptions() {
        const normalize = text => text.toLowerCase().replaceAll("ё", "е").trim();
        const term = normalize(filter.value);
        list.replaceChildren();
        for (const [key, name] of Object.entries(options[activeKind]).sort((a, b) => a[1].localeCompare(b[1], "ru"))) {
            if (!normalize(name).includes(term)) continue;
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = name;
            button.setAttribute("aria-pressed", String(key === values[activeKind]));
            button.onclick = () => {
                applyChoice({ ...values, [activeKind]: key });
                tags.querySelector("[data-kind=" + activeKind + "]").focus();
            };
            list.append(button);
        }
        if (!list.childElementCount) list.textContent = "Совпадений нет";
    }

    tags.addEventListener("click", event => {
        const button = event.target.closest("button");
        if (!button) return;
        const { kind, clear } = button.dataset;
        if (clear) return applyChoice({ ...values, [clear]: "" });
        if (kind === activeKind && !editor.hidden) return closeEditor();
        closeEditor();
        activeKind = kind;
        button.setAttribute("aria-expanded", "true");
        editor.hidden = false;
        filter.value = "";
        showOptions();
        filter.focus();
    });
    filter.addEventListener("input", showOptions);
    editor.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            event.preventDefault();
            closeEditor();
            tags.querySelector("[data-kind=" + activeKind + "]").focus();
        } else if (event.key === "Enter" && event.target === filter) {
            event.preventDefault();
            list.querySelector("button")?.click();
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const buttons = [filter, ...list.querySelectorAll("button")];
            buttons[buttons.indexOf(event.target) + (event.key === "ArrowDown" ? 1 : -1)]?.focus();
        }
    });
    document.addEventListener("pointerdown", event => {
        if (!editor.contains(event.target) && !tags.contains(event.target)) closeEditor();
    });

    async function recognize() {
        clearTimeout(timer);
        const text = query.value.trim();
        if (!text) {
            status.textContent = "Укажите профессию, отрасль деятельности или оба параметра";
            return;
        }
        const controller = new AbortController();
        parsing = controller;
        status.textContent = "Определяем профессию и отрасль…";
        try {
            const response = await fetch(form.dataset.parse + "?" + new URLSearchParams({ q: text }),
                { signal: controller.signal });
            const result = await response.json();
            if (controller.signal.aborted) return;
            ready = Boolean(result.job || result.sector);
            values = { job: result.job || "", sector: result.sector || "" };
            status.textContent = result.message || "";
            for (const choice of result.choices || []) {
                const button = document.createElement("button");
                button.type = "button";
                button.textContent = [options.job[choice.job], options.sector[choice.sector]].filter(Boolean).join(" · ");
                button.onclick = () => applyChoice(choice);
                choices.append(button);
            }
        } catch {
            if (controller.signal.aborted) return;
            status.textContent = "Распознавание недоступно. Выберите параметры вручную.";
        } finally {
            if (!controller.signal.aborted) {
                parsing = null;
                tags.hidden = false;
                updateTags();
            }
        }
    }

    function scheduleRecognition() {
        clearTimeout(timer);
        parsing?.abort();
        parsing = null;
        invalidate();
        closeEditor();
        ready = false;
        values = { job: "", sector: "" };
        status.textContent = "";
        tags.hidden = true;
        choices.replaceChildren();
        timer = setTimeout(recognize, 350);
    }

    query.addEventListener("input", scheduleRecognition);
    byId("experience").addEventListener("change", () => {
        if (!form.hidden) invalidate();
    });
    async function search({ reuse = "", force = false } = {}) {
        if (form.hidden || searching || parsing) return;
        if (!ready) {
            if (!status.textContent) await recognize();
            return;
        }
        const body = new FormData(form);
        body.set("job", values.job);
        body.set("sector", values.sector);
        body.set("experience", byId("experience").value);
        const key = JSON.stringify([values, body.get("experience")]);
        if (!reuse && !force && completed === key && Date.now() - completedAt < 300000) {
            byId("rank-results").scrollIntoView({ behavior: "smooth" });
            return;
        }
        closeEditor();
        const controller = new AbortController();
        searching = controller;
        submit.disabled = true;
        clearSuggestions();
        snapshot = "";
        output.replaceChildren();
        form.dispatchEvent(new CustomEvent("direction:reset"));
        showStatus("");
        retry.hidden = true;
        loader.hidden = false;
        ranking.setAttribute("aria-busy", "true");
        if (reuse) body.set("snapshot", reuse);
        try {
            const response = await fetch(form.action, { method: "POST", body, signal: controller.signal });
            if (!response.ok) throw new Error();
            const result = await response.json();
            if (controller.signal.aborted) return;
            loader.hidden = true;
            output.innerHTML = result.details;
            for (const element of [ranking, output]) {
                element.classList.remove("seeker-reveal");
                void element.offsetWidth;
                element.classList.add("seeker-reveal");
            }
            form.dispatchEvent(new CustomEvent("direction:results", { detail: result.rows }));
            retry.hidden = !result.unavailable && !result.limited;
            showStatus(result.unavailable ? "Не удалось получить данные hh.ru. Повторите поиск."
                : result.limited ? "Доступна часть данных. Подробности по источникам указаны под рейтингом."
                : result.rows.length ? "" : "По этим условиям вакансий не найдено.");
            snapshot = result.unavailable ? "" : result.snapshot;
            lastLimited = result.limited;
            if (snapshot) suggest(snapshot, lastLimited);
            completed = result.rows.length && !result.limited ? key : "";
            completedAt = Date.now();
        } catch {
            if (!controller.signal.aborted) {
                showStatus("Не удалось получить вакансии. Повторите подбор.");
                retry.hidden = false;
            }
        } finally {
            if (!controller.signal.aborted) {
                loader.hidden = true;
                ranking.removeAttribute("aria-busy");
                submit.disabled = false;
                searching = null;
            }
        }
    }
    form.addEventListener("submit", event => {
        event.preventDefault();
        search();
    });
    if (query.value && !form.hidden) scheduleRecognition();
})();
