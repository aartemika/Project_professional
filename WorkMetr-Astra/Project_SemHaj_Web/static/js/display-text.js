// Меняем только видимый текст. У option без value сначала сохраняем исходное значение формы.
(() => {
    const dash = /[–—]/;
    function format(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            const parent = node.parentElement;
            if (!parent || !dash.test(node.data) || parent.closest("script,style,textarea,code,pre,[contenteditable]")) return;
            if (parent.matches("option:not([value])")) parent.value = parent.value;
            node.data = node.data.replace(/[–—]/g, "-");
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return;
        for (const attr of ["title","aria-label","placeholder","data-preview-description"]) {
            const value = node.getAttribute(attr);
            if (value && dash.test(value)) node.setAttribute(attr, value.replace(/[–—]/g, "-"));
        }
        for (const child of node.childNodes) format(child);
    }
    format(document.documentElement);
    new MutationObserver(records => {
        for (const record of records) {
            if (record.type === "childList") record.addedNodes.forEach(format);
            else format(record.target);
        }
    }).observe(document.documentElement, {subtree:true, childList:true, characterData:true,
        attributeFilter:["title","aria-label","placeholder","data-preview-description"]});
})();
