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
    const emptyChoice = { job: "", job_text: "", sector: "" };
    let values = emptyChoice;
    let activeKind;
    let timer;
    let parsing;
    let recognitionTask;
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
    const moreProgress = byId("seeker-more-progress");
    const allIndustries = byId("all-industries");
    const undoButton = byId("seeker-undo");
    const suggestionBox = byId("seeker-recommendations");
    const salary = byId("salary");
    const salaryValue = () => Number(salary.value.replace(/\s/g,"")) || 0;
    byId("job-prefs").addEventListener("preferenceschange", invalidate);
    const tolerance = byId("range");
    const output = byId("navigator-live-results");
    const ranking = byId("rank-results");
    const number = new Intl.NumberFormat("ru");
    const rubles = value => number.format(value) + " ₽";

    function professionLabel(choice) {
        return options.job[choice.job] || choice.job_text;
    }

    function choiceLabel(choice) {
        return [professionLabel(choice), options.sector[choice.sector]].filter(Boolean).join(" · ");
    }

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
        if (change.preference) window.jobPrefs.apply(change.kind, value);
        else if (change.kind === "sector") {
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
            text.textContent = item.preference ? item.caption : label + " · " + current + " → " + proposed;
            const metrics = document.createElement("small");
            metrics.textContent = number.format(item.before) + " → " + number.format(item.after) + " объявлений";
            const gain = document.createElement("strong");
            gain.textContent = "+" + number.format(item.gain) + (item.percent !== null && item.before >= 5
                ? " (" + number.format(item.percent) + "%)" : "");
            const button = document.createElement("button");
            button.type = "button";
            button.className = "btn btn-primary";
            button.textContent = item.preference ? "Добавить" : { salary: "Снизить ожидание", tolerance: "Увеличить допуск", sector: "Снять отрасль" }[item.kind];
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
            (salaryValue() > 0 ? "Считаем объявления с доходом на руки в рублях за календарный месяц от нижней границы допуска. Вахты с известным циклом пересчитываем. " : "") +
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
        body.set("salary", String(Math.ceil(salaryValue())));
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
            if ((professionLabel(values) && values.sector) || byId("job-prefs").querySelector('[aria-pressed=true]:not([value=""])')) {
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
            if (!undo.preference && (field === salary ? salaryValue() : Number(field.value)) !== undo.proposed) setUndo(null);
        }
        if (snapshot && !searching) suggestionTimer = setTimeout(() => suggest(snapshot, lastLimited), 300);
    }

    let lastCanContinue = false;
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
    allIndustries.onclick = () => {
        if (searching || !values.sector || !professionLabel(values)) return;
        const change = {kind: "sector", current: values.sector, snapshot, originalQuery: query.value};
        apply(change, "");
        setUndo(change);
        search({reuse: change.snapshot});
    };
    retry.onclick = () => search(lastCanContinue && snapshot ? { more: true, reuse: snapshot } : { force: true });

    function closeEditor() {
        editor.hidden = true;
        tags.querySelectorAll("[data-kind]").forEach(button => button.setAttribute("aria-expanded", "false"));
    }

    function invalidate() {
        allIndustries.hidden = true;
        searching?.abort();
        searching = null;
        completed = "";
        snapshot = "";
        clearSuggestions();
        setUndo(null);
        showStatus("");
        loader.hidden = retry.hidden = moreProgress.hidden = true;
        ranking.removeAttribute("aria-busy");
        byId("navigator-live-results").replaceChildren();
        form.dispatchEvent(new CustomEvent("direction:reset"));
        submit.disabled = false;
    }

    function updateTags() {
        const labels = { job: professionLabel(values), sector: options.sector[values.sector] };
        for (const [kind, label] of Object.entries(labels)) {
            tags.querySelector("[data-kind=" + kind + "] strong").textContent = label || "Любая";
            tags.querySelector("[data-clear=" + kind + "]").hidden = !label;
        }
    }

    function stopRecognition() {
        clearTimeout(timer);
        parsing?.abort();
        parsing = null;
        recognitionTask = null;
    }

    function applyChoice(choice) {
        stopRecognition();
        invalidate();
        values = { ...emptyChoice, ...choice };
        const label = choiceLabel(values);
        query.value = label.length <= query.maxLength ? label : professionLabel(values) || label;
        ready = Boolean(query.value);
        choices.replaceChildren();
        status.textContent = values.job_text ? "Поиск по названию вакансии."
            : ready ? "" : "Укажите профессию, отрасль деятельности или оба параметра";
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
                const choice = { ...values, [activeKind]: key };
                if (activeKind === "job") choice.job_text = "";
                applyChoice(choice);
                tags.querySelector("[data-kind=" + activeKind + "]").focus();
            };
            list.append(button);
        }
        const title = filter.value.trim();
        if (activeKind === "job" && /\p{L}/u.test(title)) {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = "Искать по названию «" + title + "»";
            button.setAttribute("aria-pressed", String(title === values.job_text));
            button.onclick = () => {
                applyChoice({ ...values, job: "", job_text: title });
                tags.querySelector("[data-kind=job]").focus();
            };
            list.append(button);
        }
        if (!list.childElementCount) list.textContent = "Совпадений нет";
    }

    tags.addEventListener("click", event => {
        const button = event.target.closest("button");
        if (!button) return;
        const { kind, clear } = button.dataset;
        if (clear) {
            applyChoice(clear === "job" ? { ...values, job: "", job_text: "" } : { ...values, sector: "" });
            return;
        }
        if (kind === activeKind && !editor.hidden) return closeEditor();
        closeEditor();
        activeKind = kind;
        button.setAttribute("aria-expanded", "true");
        editor.hidden = false;
        filter.value = kind === "job" ? values.job_text : "";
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
            const response = await fetch(form.dataset.parse + "?" + new URLSearchParams({ q: text, seeker: "1" }),
                { signal: controller.signal });
            const result = await response.json();
            if (controller.signal.aborted) return;
            const recognized = result.partial || result;
            values = { ...emptyChoice, job: recognized.job || "", job_text: recognized.job_text || "",
                sector: recognized.sector || "" };
            ready = Boolean(!result.partial && (professionLabel(values) || values.sector));
            status.textContent = result.message || (values.job_text ? "Поиск по названию вакансии." : "");
            const suggestions = result.partial ? [result.partial] : (result.choices || []);
            for (const choice of suggestions) {
                const button = document.createElement("button");
                button.type = "button";
                const label = choiceLabel(choice);
                button.textContent = result.partial ? "Искать по распознанному · " + label : label;
                button.onclick = () => applyChoice(choice);
                choices.append(button);
            }
        } catch {
            if (controller.signal.aborted) return;
            status.textContent = "Распознавание недоступно. Задайте название и отрасль через плашки.";
        } finally {
            if (!controller.signal.aborted) {
                parsing = null;
                tags.hidden = false;
                updateTags();
            }
        }
    }

    function requestRecognition() {
        clearTimeout(timer);
        if (!recognitionTask) {
            const task = recognize();
            recognitionTask = task;
            task.finally(() => {
                if (recognitionTask === task) recognitionTask = null;
            });
        }
        return recognitionTask;
    }

    function scheduleRecognition() {
        stopRecognition();
        invalidate();
        closeEditor();
        ready = false;
        values = emptyChoice;
        status.textContent = "";
        tags.hidden = true;
        choices.replaceChildren();
        timer = setTimeout(requestRecognition, 350);
    }

    query.addEventListener("input", scheduleRecognition);
    byId("experience").addEventListener("change", () => {
        if (!form.hidden) invalidate();
    });
    async function search({ reuse = "", force = false, more = false } = {}) {
        if (form.hidden || searching) return;
        const originalQuery = query.value;
        if (recognitionTask) await recognitionTask;
        else if (!ready && !status.textContent) await requestRecognition();
        if (!ready || form.hidden || searching || query.value !== originalQuery) return;
        const body = new FormData(form);
        body.set("job", values.job);
        body.set("job_text", values.job_text);
        body.set("sector", values.sector);
        body.set("experience", byId("experience").value);
        window.jobPrefs.append(body);
        const key = JSON.stringify([...body]);
        if (!reuse && !force && completed === key && Date.now() - completedAt < 300000) {
            byId("rank-results").scrollIntoView({ behavior: "smooth" });
            return;
        }
        closeEditor();
        const controller = new AbortController();
        searching = controller;
        submit.disabled = true;
        allIndustries.hidden = true;
        clearSuggestions();
        if (!more) {
            snapshot = "";
            output.replaceChildren();
            form.dispatchEvent(new CustomEvent("direction:reset"));
        }
        showStatus("");
        retry.hidden = true;
        loader.hidden = more;
        moreProgress.hidden = !more;
        ranking.setAttribute("aria-busy", "true");
        body.set("track_pages", "1");
        if (reuse) body.set("snapshot", reuse);
        if (more) body.set("more", "1");
        try {
            const send = () => fetch(form.action, { method: "POST", body, signal: controller.signal });
            let response = await send();
            // Only retry a request explicitly rejected before the search started.
            if (response.status === 400 && (await response.clone().text()).includes("Форма устарела")) {
                const fresh = await fetch(location.pathname, {cache: "no-store", signal: controller.signal});
                const doc = new DOMParser().parseFromString(await fresh.text(), "text/html");
                const token = doc.querySelector("#direction-form [name=csrf_token]")?.value;
                if (fresh.ok && token && !controller.signal.aborted) {
                    document.querySelectorAll("input[name=csrf_token]").forEach(input => input.value = token);
                    body.set("csrf_token", token);
                    response = await send();
                }
            }
            if (controller.signal.aborted) return;
            if (response.status === 409 && more) {
                lastCanContinue = false;
                retry.textContent = "Повторить поиск";
                retry.hidden = false;
                const failure = await response.json();
                if (!controller.signal.aborted) showStatus(failure.message);
                return;
            }
            if (!response.ok) {
                const message = response.status === 400 ? "Проверьте параметры или обновите страницу."
                    : response.status === 429 ? "Слишком много запросов. Повторите поиск позже."
                    : "Сервер не завершил поиск (" + response.status + "). Повторите подбор.";
                throw Object.assign(new Error(), {searchMessage: message});
            }
            const result = await response.json();
            if (controller.signal.aborted) return;
            loader.hidden = true;
            output.innerHTML = result.details;
            for (const element of [ranking, output]) {
                element.classList.remove("seeker-reveal");
                void element.offsetWidth;
                element.classList.add("seeker-reveal");
            }
            const populated = result.rows.filter(d => (d.preference_count ?? d.count) >= 5).length;
            allIndustries.hidden = !values.sector || !professionLabel(values) || result.unavailable || populated >= 3;
            form.coverage = result.coverage || [];
            form.dispatchEvent(new CustomEvent("direction:results", { detail: result.rows }));
            lastCanContinue = Boolean(result.can_continue && !result.unavailable);
            retry.textContent = lastCanContinue ? "Подгрузить ещё вакансии" : "Повторить поиск";
            retry.hidden = !result.unavailable && !lastCanContinue;
            showStatus(result.unavailable ? "Не удалось получить данные hh.ru и SuperJob. Повторите поиск."
                : lastCanContinue ? "Можно проверить ещё вакансии. Текущий рейтинг доступен и обновится после догрузки."
                : result.limited ? "Рейтинг построен по доступным данным."
                : result.rows.length ? "" : "По этим условиям вакансий не найдено.");
            if (!result.rows.length && form.coverage.length) showStatus(form.coverage.join(" "));
            snapshot = result.unavailable ? "" : result.snapshot;
            const research = byId("open-research");
            research.hidden = true;
            if (snapshot && result.rows.length) {
                try {
                    sessionStorage.setItem("market-snapshot", snapshot);
                    research.hidden = false;
                    research.onclick = () => {
                        sessionStorage.setItem("market-snapshot", snapshot);
                        const tab = window.open("about:blank", "_blank");
                        if (tab) {
                            tab.opener = null;
                            tab.location.replace("/analysis#current");
                        } else location.assign("/analysis#current");
                        return false;
                    };
                } catch { /* Хранилище вкладки отключено. */ }
            }
            lastLimited = result.limited;
            if (snapshot) suggest(snapshot, lastLimited);
            completed = result.rows.length && !result.limited ? key : "";
            completedAt = Date.now();
        } catch (error) {
            if (!controller.signal.aborted) {
                showStatus(more ? "Не удалось догрузить вакансии. Предыдущий рейтинг доступен." : error.searchMessage || "Не удалось загрузить результаты. Проверьте соединение и повторите подбор.");
                if (!more) retry.textContent = "Повторить поиск";
                retry.hidden = false;
            }
        } finally {
            if (!controller.signal.aborted) {
                loader.hidden = moreProgress.hidden = true;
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
