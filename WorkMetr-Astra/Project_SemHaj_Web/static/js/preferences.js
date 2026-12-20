(() => {
    const $ = id => document.getElementById(id);
    const root = $("job-prefs"), salary = $("salary"), edu = $("pref-edu");
    const hours = $("hours-options"), input = $("skill-text"), tags = $("skill-tags");
    const toggle = $("pref-toggle"), skills = new Set();
    const groups = [...root.querySelectorAll("[data-group]")];
    const selected = group => [...group.querySelectorAll('[aria-pressed=true]')].map(b => b.value).filter(Boolean);
    const format = digits => digits.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    const clean = text => text.replace(/\D/g, "");
    salary.addEventListener("beforeinput", event => {
        if (salary.type !== "text" || !event.cancelable) return;
        if (event.inputType === "insertText" && event.data?.length === 1 && /\D/.test(event.data)) event.preventDefault();
        const i = salary.selectionStart;
        if (i !== salary.selectionEnd) return;
        if (event.inputType === "deleteContentBackward" && salary.value[i-1] === " ") salary.setSelectionRange(i-2, i);
        if (event.inputType === "deleteContentForward" && salary.value[i] === " ") salary.setSelectionRange(i, i+2);
    });
    salary.addEventListener("input", () => {
        if (salary.type !== "text") return;
        const left = clean(salary.value.slice(0, salary.selectionStart)).length;
        const value = format(clean(salary.value));
        if (salary.value === value) return;
        salary.value = value;
        let pos = 0, n = 0;
        while (pos < value.length && n < left) if (value[pos++] !== " ") n++;
        salary.setSelectionRange(pos, pos);
    });
    toggle.onclick = () => {
        const open = toggle.getAttribute("aria-expanded") !== "true";
        toggle.setAttribute("aria-expanded", open);
        $("pref-body").inert = !open;
    };
    function changed() {
        const n = Number(selected(hours).length > 0) + Number(!!edu.value) + Number(!!skills.size);
        $("pref-count").textContent = n || "";
        $("pref-reset").hidden = !n;
        const summary = [];
        if (selected(hours).length) summary.push(selected(hours).join(" или "));
        if (edu.value) summary.push(edu.selectedOptions[0].textContent);
        if (skills.size) summary.push([...skills].slice(0, 3).join(", ") + (skills.size > 3 ? " +" + (skills.size - 3) : ""));
        $("pref-summary").textContent = summary.join("  ·  ") || "Рабочий день, образование и навыки";
        $("remote-note").hidden = !selected(groups[0]).includes("REMOTE");
        root.dispatchEvent(new Event("preferenceschange"));
    }
    function choose(group, values) {
        for (const b of group.querySelectorAll("button"))
            b.setAttribute("aria-pressed", b.value ? values.includes(b.value) : !values.length);
    }
    for (const group of groups) group.onclick = e => {
        const b = e.target.closest("button");
        if (!b) return;
        const list = selected(group);
        choose(group, !b.value ? [] : list.includes(b.value) ? list.filter(v => v !== b.value) : [...list, b.value]);
        changed();
    };
    $("hours-options").onclick = event => {
        const button = event.target.closest("button");
        if (!button) return;
        const values = selected(hours);
        choose(hours, !button.value ? [] : values.includes(button.value)
            ? values.filter(value => value !== button.value) : [...values, button.value]);
        changed();
    };
    $("pref-reset").onclick = () => {
        edu.value = input.value = "";
        choose(hours, []);
        skills.clear();
        tags.replaceChildren();
        changed();
        $("hours-options").querySelector("button").focus();
    };
    edu.onchange = changed;
    const dictionary = ["Excel","Python","SQL","1С","JavaScript","Java","PostgreSQL","Power BI","Word","AutoCAD","Figma","Английский язык","Деловая переписка","Работа с клиентами","Ведение переговоров","Бухгалтерский учёт","Чтение чертежей","Управление проектами","Git","C++","C#","React","Adobe Photoshop","Консультирование","Подготовка договоров"];
    for (const key of dictionary) $("skill-list").append(new Option(key,key));
    function add() {
        const key = input.value.trim().replace(/\s+/g," ");
        if (!key) return;
        input.value = "";
        if (skills.size >= 15 || [...skills].some(x => x.toLowerCase() === key.toLowerCase())) return;
        skills.add(key);
        const tag = document.createElement("button");
        tag.type = "button";
        tag.textContent = key + "  ×";
        tag.setAttribute("aria-label", "Удалить " + key);
        tag.onclick = () => { skills.delete(key); tag.remove(); changed(); input.focus(); };
        tags.append(tag);
        changed();
    }
    input.onkeydown = e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); add(); } };
    input.oninput = e => { if (!e.inputType && dictionary.includes(input.value)) add(); };
    input.onchange = add;
    input.addEventListener("paste", e => {
        const text = e.clipboardData.getData("text");
        if (!/[,;\n]/.test(text)) return;
        e.preventDefault();
        for (const name of text.split(/[,;\n]/)) { input.value = name.trim().slice(0,60); add(); }
    });
    window.jobPrefs = {
        mode(seeker, value) {
            root.hidden = !seeker;
            salary.type = seeker ? "text" : "number";
            salary.value = seeker ? format(String(value || "")) : value || "";
        },
        formats() { return selected(groups[0]); },
        append(body) {
            for (const group of groups) for (const value of selected(group)) body.append(group.dataset.group, value);
            for (const value of selected(hours)) body.append("hours", value);
            if (edu.value) body.set("education",edu.value);
            for (const skill of skills) body.append("skill",skill);
        },
        apply(kind, values) {
            if (kind === "hours") choose(hours, values);
            else choose(groups.find(g => g.dataset.group === kind), values);
            changed();
        }
    };
})();
