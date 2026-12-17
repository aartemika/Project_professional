(() => {
    const $ = id => document.getElementById(id);
    const root = $("job-prefs"), salary = $("salary"), hours = $("pref-hours"), edu = $("pref-edu");
    const extra = $("extra-hours").querySelector("input"), input = $("skill-text"), tags = $("skill-tags");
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
        const n = Number(!!hours.value) + Number(!!edu.value) + Number(!!skills.size);
        $("pref-count").textContent = n || "";
        $("pref-reset").hidden = !n;
        const summary = [];
        if (hours.value) summary.push(hours.value + (extra.checked ? " или 8 часов" : ""));
        if (edu.value) summary.push(edu.selectedOptions[0].textContent);
        if (skills.size) summary.push([...skills].slice(0, 3).join(", ") + (skills.size > 3 ? " +" + (skills.size - 3) : ""));
        $("pref-summary").textContent = summary.join("  ·  ") || "Рабочий день, образование и навыки";
        choose($("hours-options"), hours.value ? [hours.value] : []);
        $("remote-note").hidden = !selected(groups[0]).includes("REMOTE");
        $("extra-hours").hidden = !extra.checked;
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
        hours.value = hours.value === button.value ? "" : button.value;
        hours.dispatchEvent(new Event("change"));
    };
    $("pref-reset").onclick = () => {
        hours.value = edu.value = input.value = "";
        extra.checked = false;
        skills.clear();
        tags.replaceChildren();
        changed();
        $("hours-options").querySelector("button").focus();
    };
    hours.onchange = () => { extra.checked = false; changed(); };
    edu.onchange = extra.onchange = changed;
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
            if (hours.value) body.append("hours", hours.value);
            if (extra.checked) body.append("hours","8 часов");
            if (edu.value) body.set("education",edu.value);
            for (const skill of skills) body.append("skill",skill);
        },
        apply(kind, values) {
            if (kind === "hours") { hours.value = values[0]; extra.checked = values.length > 1; }
            else choose(groups.find(g => g.dataset.group === kind), values);
            changed();
        }
    };
})();
