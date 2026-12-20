(() => {
    const button = document.getElementById("sj-more");
    if (!button) return;
    const error = document.getElementById("sj-more-error");
    const count = document.getElementById("sj-count");
    const results = document.getElementById("sj-results");
    const limit = Number(button.dataset.limit);
    const pageSize = Number(button.dataset.pageSize);
    const vacancyWord = (n) => n % 10 === 1 && n % 100 !== 11 ? "вакансию" :
        [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "вакансии" : "вакансий";
    const updateButton = () => {
        const remaining = Math.min(Number(button.dataset.total), limit) - Number(button.dataset.shown);
        const next = Math.min(pageSize, Math.max(0, remaining));
        button.textContent = `Показать ещё ${next} ${vacancyWord(next)}`;
    };
    button.addEventListener("click", async () => {
        button.disabled = true;
        button.textContent = "Загружаем…";
        error.hidden = true;
        const params = new URLSearchParams({
            source: button.dataset.source,
            keyword: button.dataset.keyword,
            town: button.dataset.town,
            page: button.dataset.page,
        });
        try {
            const response = await fetch(button.dataset.url + "?" + params, { headers: { Accept: "application/json" } });
            const data = await response.json();
            if (!response.ok || data.error) throw new Error(data.error || "Не удалось загрузить вакансии.");
            const page = document.createElement("template");
            page.innerHTML = data.html;
            const firstWithoutSalary = results.querySelector('[data-has-salary="false"]');
            for (const card of Array.from(page.content.children)) {
                if (card.dataset.hasSalary === "true" && firstWithoutSalary) {
                    firstWithoutSalary.before(card);
                } else {
                    results.append(card);
                }
            }
            const shown = Number(button.dataset.shown) + data.added;
            button.dataset.shown = shown;
            button.dataset.total = data.total;
            button.dataset.page = data.next_page;
            const limitNote = data.total > limit
                ? ` (${button.dataset.sourceName} позволяет просмотреть до ${limit})`
                : "";
            count.textContent = `Найдено: ${data.total} · показано: ${shown}${limitNote}`;
            if (!data.has_more || !data.added) { button.remove(); return; }
        } catch (ex) {
            error.textContent = ex.message || "Не удалось загрузить вакансии. Попробуйте ещё раз.";
            error.hidden = false;
        }
        button.disabled = false;
        if (error.hidden) updateButton();
        else button.textContent = "Повторить загрузку";
    });
})();
