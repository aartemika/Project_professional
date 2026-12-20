/* Карта главной: нажатие на город раскрывает карточку с короткими фактами. Работает без интернета. */
(function () {
    const container = document.getElementById("city-map");
    if (!container) return;
    const points = JSON.parse(document.getElementById("map-data").textContent);
    const panel = document.getElementById("city-panel");

    const SCALE = 1000;
    const COLORS = ["#54bafa","#2386dc","#105ba8","#0b345f"];

    const rad = Math.PI / 180;
    const [lat1, lat2, lat0, lon0] = [52 * rad, 64 * rad, 60 * rad, 100 * rad];
    const n = (Math.sin(lat1) + Math.sin(lat2)) / 2;
    const c = Math.cos(lat1) ** 2 + 2 * n * Math.sin(lat1);
    const rho = (lat) => Math.sqrt(c - 2 * n * Math.sin(lat)) / n;
    function project(lon, lat) {
        const theta = n * (lon * rad - lon0);
        const r = rho(lat * rad);
        return L.latLng((rho(lat0) - r * Math.cos(theta)) * SCALE, r * Math.sin(theta) * SCALE);
    }
    function colorFor(pos) {
        const place = Math.min(Math.max(pos, 0), 1) * (COLORS.length - 1);
        const low = Math.floor(place), high = Math.min(low + 1, COLORS.length - 1);
        const ch = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
        const [a, b] = [ch(COLORS[low]), ch(COLORS[high])];
        return "rgb(" + a.map((v, i) => Math.round(v + (b[i] - v) * (place - low))).join(",") + ")";
    }
    const el = (tag, text, cls) => { const x = document.createElement(tag); if (text !== undefined) x.textContent = text; if (cls) x.className = cls; return x; };


    const layers=document.querySelectorAll('#layers button');
    const list=document.getElementById('place-list');
    const scale=document.getElementById('scale');
    const fmt=(n,unit="")=>n==null?"Нет данных":n.toLocaleString("ru",{maximumFractionDigits:1})+unit;
    const values=[p=>p.count,p=>p.median,p=>p.known>=5?100*p.remote/p.known:null];
    const unit=[""," ₽","%"];
    const map=L.map(container,{crs:L.CRS.Simple,minZoom:-4,maxZoom:4,zoomSnap:.1,scrollWheelZoom:false,attributionControl:false});
    if(!points.length){panel.textContent="Нет данных для карты";return;}
    const markers=new Map();
    const bounds=L.latLngBounds(points.map(p=>project(p.lon,p.lat)));
    let chosen=points[0],layer=0,comparison=null;
    function fit(){map.invalidateSize();map.fitBounds(bounds,{padding:[32,35],animate:false});}
    fit();
    const reset=el("button","Все города","atlas-reset");
    reset.onclick=fit;
    container.after(reset);
    function pick(p){
        chosen=p;
        const y=list.scrollTop;
        draw();
        list.scrollTop=y;
        const pos=markers.get(p).getLatLng();
        map.panInside(pos,{padding:[35,40]});
    }
    for(const p of points){
        const marker=L.circleMarker(project(p.lon,p.lat),{weight:2,fillOpacity:1})
            .bindTooltip(p.city,{direction:"top",opacity:1}).addTo(map);
        marker.on("click",()=>pick(p));
        const node=marker.getElement();
        node.setAttribute("role","button");
        node.setAttribute("tabindex","0");
        node.addEventListener("keydown",event=>{
            if(event.key==="Enter"||event.key===" "){
                event.preventDefault();pick(p);node.focus({preventScroll:true});
            }
        });
        markers.set(p,marker);
    }
    function draw(){
        const value=values[layer],format=n=>fmt(n,unit[layer]);
        const nums=points.map(value).filter(Number.isFinite);
        const lo=Math.min(...nums),hi=Math.max(...nums);
        list.replaceChildren();
        for(const p of [...points].sort((a,b)=>(value(b)??-1)-(value(a)??-1))){
            const v=value(p),k=v==null?0:(v-lo)/(hi-lo||1);
            const marker=markers.get(p),active=chosen===p;
            marker.setStyle({color:active?"#0c2942":"white",weight:active?3:2,fillColor:v==null?"#9ca8af":colorFor(k)});
            marker.setRadius(7+5*k);
            marker.getElement().setAttribute("aria-label",p.city+" · "+format(v));
            marker.getElement().setAttribute("aria-pressed",String(active));
            marker.setTooltipContent(el("span",p.city+" · "+format(v)));
            const btn=el("button");
            btn.append(el("span",p.city),el("b",format(v)));
            btn.setAttribute("aria-pressed",String(active));
            btn.onclick=()=>{pick(p);list.querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});};
            list.append(btn);
        }
        markers.get(chosen).bringToFront();
        scale.replaceChildren(el("span",["Число объявлений","Медиана на руки в месяц","Удалённо среди известных форматов"][layer]));
        if(nums.length)scale.append(el("b",format(lo)),el("i"),el("b",format(hi)));
        const p=chosen;
        panel.replaceChildren();
        const head=el("div");
        head.append(el("h3",p.city),el("small",p.dates?.join(", ")||"Архив hh.ru"));
        panel.append(head);
        for(const [label,v] of [["Объявления",fmt(p.count)],["Медиана на руки · сумм "+fmt(p.n),fmt(p.median," ₽")],["Удалённо · из "+fmt(p.known),fmt(values[2](p),"%")]].slice(0,layers.length)){
            const item=el("div");item.append(el("small",label),el("b",v));panel.append(item);
        }
        const link=el("a","Анализ города →","primary");
        link.href="/analysis?city="+encodeURIComponent(p.city);
        const group=el("div",undefined,"map-links");
        group.append(link);
        if(layers.length>1){
            const compare=el("button",comparison===p?"Отменить сравнение":comparison?"Сравнить с выбранным":"Выбрать для сравнения");
            compare.onclick=()=>{
                if(comparison && comparison!==p){
                    const args=new URLSearchParams();
                    args.append("city",comparison.city);args.append("city",p.city);
                    location.assign("/analysis?"+args);
                    return;
                }
                comparison=comparison?null:p;
                draw();
                panel.querySelector("button")?.focus({preventScroll:true});
            };
            group.append(compare);
            if(comparison){
                group.append(el("small",comparison===p?"Теперь выберите второй город":"Первый город · "+comparison.city));
            }
        }
        panel.append(group);
    }
    layers.forEach((b,i)=>b.onclick=()=>{layer=i;layers.forEach(x=>x.setAttribute("aria-pressed",String(x===b)));draw();});
    draw();
    if (window.ResizeObserver) new ResizeObserver(fit).observe(container);
    fetch(container.dataset.outline).then(r=>r.json()).then(data=>{
        L.geoJSON(data,{interactive:false,coordsToLatLng:c=>project(c[0],c[1]),
            style:{color:"#95b8c8",weight:1,fillColor:"#d6e6e9",fillOpacity:1}}).addTo(map).bringToBack();
    }).catch(()=>{reset.textContent="Все города · контур недоступен";});
})();
