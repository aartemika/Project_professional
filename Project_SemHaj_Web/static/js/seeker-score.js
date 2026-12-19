/* Оценка по полученной выборке. Баллы отражают совпадения, не вероятность найма. */
function seekerRating(data, salary, tolerance) {
    const halfVolume = 30;
    return data.map(d => {
        const matched = d.preference_count;
        const known = d.count - (d.unknown ?? 0);
        const pay = matched == null ? d.distribution : d.preferred_pay;
        const payCount = matched == null ? (d.salary_count ?? pay.length) : pay.length;
        const full = pay.filter(v => v >= salary).length;
        const close = pay.filter(v => v < salary && v >= salary - tolerance).length;
        const fit = salary && pay.length >= 5
            ? {value: (full + close / 2) / pay.length, full, close, n: pay.length} : null;
        const parts = {};
        function add(key, weight, v) { parts[key] = {weight, v}; }
        if (matched != null && known) add("preferences", 55, matched / known);
        if (fit) add("salary", 30, fit.value);
        if (d.skill_percent != null) add("skills", 10, d.skill_hits / d.skill_sample);
        const personal = Object.keys(parts).length > 0;
        const volume = matched ?? d.count;
        add("count", 5, volume / (volume + halfVolume));
        const total = Object.values(parts).reduce((n, p) => n + p.weight, 0);
        // Когда есть только объём, не превращаем ширину рынка в высокую личную оценку.
        const evidence = matched != null ? known : fit ? fit.n : parts.skills ? d.skill_sample : d.count;
        const confidence = evidence / (evidence + 2) * Math.min(1, evidence / 6);
        let score = 0;
        for (const part of Object.values(parts)) {
            part.points = (personal ? 100 / total : 1) * part.weight * part.v * confidence;
            score += part.points;
        }
        const missing = [];
        if (matched != null && !parts.preferences) missing.push("условия не подтверждены");
        if (salary && !fit) missing.push("зарплата (" + payCount + " из необходимых 5)");
        if (d.skills_requested && !parts.skills) missing.push("навыки (" + d.skill_sample + " из необходимых 5)");
        for (const part of Object.values(parts)) part.share = personal ? 100 * part.weight / total : 5;
        return {d, fit, parts, score, personal, evidence, missing};
    }).sort((a, b) => b.score - a.score || b.evidence - a.evidence || b.d.count - a.d.count || a.d.city.localeCompare(b.d.city, "ru"));
}
