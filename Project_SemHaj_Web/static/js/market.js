(() => {
    const $=id=>document.getElementById(id);
    const form=$("filters"),plot=$("plot");
    const fmt=v=>v==null?"Нет данных":v.toLocaleString("ru",{maximumFractionDigits:1});
    const rub=v=>v==null?"Нет данных":fmt(v)+" ₽";
    const pct=(a,b)=>b?fmt(a*100/b)+"%":"Нет данных";
    const el=(tag,text,cls="")=>{const node=document.createElement(tag);node.className=cls;if(text!=null)node.textContent=text;return node;};
    let live=location.hash==="#current",data,topic=0,controller,timer;
    const params=new URLSearchParams(location.search);
    for(const input of form.elements){
        if(input.name==="city")input.checked=params.getAll("city").includes(input.value);
        else if(input.name&&params.has(input.name))input.value=params.get(input.name);
    }
    function tabs(id,current,choose){
        Array.from($(id).children).forEach((btn,i)=>{
            btn.setAttribute("aria-pressed",String(i===current));
            btn.onclick=()=>choose(i);
        });
    }
    function row(name,value,note){
        const div=el("div",null,"plot-line");
        div.append(el("span",name),el("strong",value),el("small",note));
        return div;
    }
    function track(block,width,start=0,mid=null){
        const rail=el("div",null,"rail"),fill=el("i");
        fill.style.width=width+"%";fill.style.left=start+"%";rail.append(fill);
        if(mid!=null){const dot=el("b");dot.style.left=mid+"%";rail.append(dot);}
        rail.setAttribute("aria-hidden","true");
        block.title=Array.from(block.children).map(child=>child.textContent).join(" · ");
        block.append(rail);
    }
    function section(title,caption){
        const box=el("section",null,"figure-box");
        box.append(el("h3",title),el("p",caption));plot.append(box);
        return box;
    }
    function ranges(box,rows){
        const max=Math.max(...rows.map(r=>r.high||0),1);
        for(const r of rows){
            const item=row(r.city,rub(r.median),r.median?rub(r.low)+" - "+rub(r.high)+" · сумм "+fmt(r.n):"Сумм "+fmt(r.n)+" · нужно 5");
            if(r.median)track(item,(r.high-r.low)*100/max,r.low*100/max,r.median*100/max);
            box.append(item);
        }
    }
    function render(){
        const {summary:s,rows,hist}=data;
        plot.replaceChildren();
        tabs("topics",topic,i=>{topic=i;render();});
        $("topics").lastElementChild.hidden=live;
        if(topic===0){
            const box=section("Где больше объявлений?",live?"По подтверждённым совпадениям. Города без них указаны в охвате ниже.":"По числу вакансий в выборке. Даты сбора могут различаться.");
            const max=Math.max(1,...rows.map(r=>r.count));
            for(const r of [...rows].sort((a,b)=>b.count-a.count)){
                const item=row(r.city,fmt(r.count),pct(r.count,s.count)+" выборки · "+(r.dates.join(", ")|| (live?"подбор":"нет совпадений")));
                track(item,100*r.count/max);box.append(item);
            }
            ranges(section("Как различается оплата?","Точка - медиана за месяц. Отрезок - средние 50% сумм, от нижней до верхней четверти."),[...rows].sort((a,b)=>b.median-a.median));
        }else if(topic===1){
            const box=section("Сколько предложений в каждом диапазоне?","Тысяч рублей на руки в месяц. Правая граница относится к следующему диапазону.");
            const labels=["До 50","50-75","75-100","100-125","125-150","150-200","200-300","От 300"];
            if(hist.length){
                const cols=el("div",null,"hist");
                hist.forEach((v,i)=>{
                    const btn=el("button");btn.type="button";
                    const bar=el("i");bar.style.height=(150*v/Math.max(...hist))+"px";
                    btn.append(el("b",fmt(v)),bar,el("span",labels[i]));
                    const hint=labels[i]+" тыс. ₽ · "+fmt(v)+" из "+fmt(s.n)+" ("+pct(v,s.n)+")";
                    btn.title=hint;btn.onfocus=btn.onclick=btn.onmouseenter=()=>detail.textContent=hint;
                    cols.append(btn);
                });
                const detail=el("p","Выберите диапазон, чтобы узнать долю.");
                box.append(cols,detail);
            }else box.append(el("p","Для распределения нужно хотя бы пять сумм."));
            if(!live){
                const arr=["Без опыта","1-3 года","3-6 лет","Более 6 лет"];
                ranges(section("Какую оплату предлагают при разном опыте?","Медиана и центральные 50% сумм. Разница может объясняться и разными должностями."),data.experience.map(([city,v])=>({city,...v})).sort((a,b)=>arr.indexOf(a.city)-arr.indexOf(b.city)));
            }else ranges(section("Оплата по городам","Медиана и центральные 50% месячных сумм на руки."),rows);
        }else if(topic===2){
            if(live && data.skills?.length){
                const skillBox=section("Где упоминают ваши навыки?","Хотя бы один из списка · "+data.requested.join(", ")+". Доля среди объявлений с проверенными тегами, от пяти проверок.");
                for(const r of data.skills){
                    if(!r.count) continue;
                    const item=row(r.city,r.checked>=5?pct(r.hits,r.checked):"Мало данных",
                        "Совпадений "+r.hits+" · проверено "+r.checked+" из "+r.count);
                    if(r.checked>=5)track(item,100*r.hits/r.checked);
                    skillBox.append(item);
                }
            }
            const box=section("Какие форматы встречаются?","У "+fmt(s.known)+" из "+fmt(s.count)+" объявлений известен формат. Варианты могут сочетаться.");
            for(const [name,v] of data.formats){
                const item=row(name,pct(v,s.known),fmt(v)+" из "+fmt(s.known));
                if(s.known)track(item,100*v/s.known);
                box.append(item);
            }
            const cities=section("Где предлагают удалённую работу?","Доля среди объявлений с известным форматом. Город указан по месту публикации.");
            for(const r of rows){
                const item=row(r.city,pct(r.remote,r.known),fmt(r.remote)+" из "+fmt(r.known));
                if(r.known)track(item,100*r.remote/r.known);
                cities.append(item);
            }
        }else{
            if(form.elements.field.value){
                section("Выбрана одна сфера","Снимите фильтр сферы для сравнения структуры вакансий.");
                return;
            }
            const box=section("Какие сферы выделяются в городах?","До восьми крупнейших сфер выборки. Число - доля в городе. Выберите ячейку, чтобы увидеть количество и специализацию.");
            const info=el("p","Коэффициент больше 1 означает долю выше общей.");
            info.setAttribute("aria-live","polite");box.append(info);
            if(rows.length>2 && window.innerWidth<900) box.append(el("small","Прокрутите таблицу вправо, чтобы увидеть остальные города."));
            const grid=el("div",null,"heat");grid.style.setProperty("--cities",rows.length);
            grid.append(el("span","Сфера"));rows.forEach(r=>grid.append(el("b",r.city)));
            for(const name of data.fields){
                grid.append(el("span",name));
                for(const r of rows){
                    const {num=0,ratio}=r.fields[name]||{};
                    const btn=el("button",r.count?pct(num,r.count):"-");
                    const hint=r.city+" · "+name+" · "+num+" из "+r.count+(ratio!=null?" · коэффициент "+fmt(ratio):" · мало данных для коэффициента");
                    btn.title=hint;btn.setAttribute("aria-label",hint);
                    btn.onfocus=btn.onmouseenter=btn.onclick=()=>info.textContent=hint;
                    btn.style.background="rgba(13,157,150,"+Math.min(.44,num*1.6/(r.count||1))+")";
                    grid.append(btn);
                }
            }
            box.append(grid,el("small","Коэффициент = доля сферы в городе / доля этой сферы по всем городам архива при тех же фильтрах. Минимум 30 объявлений в городе и 10 в сфере города. При выборе одной сферы доля всегда 100%."));
        }
    }
    function display(){
        const {summary:s,rows}=data;
        if(!s.count){
            $("progress").textContent=live?"Нет подтверждённых совпадений для анализа.":"Нет совпадений. Уберите один фильтр или сократите название.";
            return;
        }
        $("progress").textContent="";
        $("findings").hidden=false;
        const paid=rows.filter(r=>r.median&&r.n>=30).sort((a,b)=>b.median-a.median);
        $("story").textContent=paid.length>=2&&paid[0].median>paid[1].median?
            "Лидер по медиане - "+paid[0].city+" · "+rub(paid[0].median):
            rows.length===1?rows[0].city:"Что предлагают работодатели";
        $("source-line").textContent=(live?data.label+" · Расчёт "+data.checked+" · hh.ru и дополнения SuperJob после сверки. "+(data.sources.some(r=>r.partial)?"Выдача неполная. ":""):
            "Архив hh.ru · "+[...new Set(rows.flatMap(r=>r.dates))].sort().join(", ")+". ")+
            (paid.length>=2?"Для сравнения лидеров учтены города с 30 и более суммами ("+paid.length+").":"");
        $("totals").replaceChildren();
        for(const [name,value,note] of [["Объявления",fmt(s.count),live?"По условиям подбора":"В выбранных городах"],["Медиана на руки",rub(s.median),"Сумм за месяц · "+fmt(s.n)],live?["Известна сумма на руки",pct(s.n,s.count),"Подтверждена на hh.ru"]:["Оплата указана",pct(s.shown,s.count),"Любой период и налоговый статус"],["Удалённая работа",pct(s.remote,s.known),fmt(s.remote)+" из "+fmt(s.known)+" с форматом"]]){
            const block=el("div");block.append(el("span",name),el("b",value),el("small",note));$("totals").append(block);
        }
        $("basis").textContent=live?"Включены вакансии по профессии и отрасли с выбранными условиями работы. Зарплата и навыки не исключают объявления. Вероятные дубли сверены, возможны повторы. Для вахты с известным циклом учтён отдых. По городам ниже показан охват до проверки условий.":"Архив hh.ru по месту публикации. Один ID учитывается один раз. Города собирались в разные дни, поэтому сравнение приблизительное. Фильтр сферы относится к вакансии, а не к отрасли компании.";
        $("coverage").replaceChildren();
        for(const r of data.sources||[])$("coverage").append(el("p",r.city+" · hh.ru "+fmt(r.hh)+" "+r.when+" · SuperJob добавлено "+fmt(r.sj)+(r.partial?" · неполная выдача":"")));
        render();
    }
    async function run(){
        const task=controller=new AbortController();
        const q=new URLSearchParams(new FormData(form));
        for(const k of [...q.keys()])if(!q.get(k))q.delete(k);
        $("every").setAttribute("aria-pressed",String(!q.has("city")));
        $("progress").textContent="Считаем показатели…";
        try{
            let opt={signal:task.signal};
            if(live){
                const token=sessionStorage.getItem("market-snapshot");
                if(!token){$("progress").textContent="Сначала запустите подбор. Ссылка на графики появится рядом с отчётом.";return;}
                opt.method="POST";opt.body=new URLSearchParams({csrf_token:$("research-token").value,snapshot:token});
            }
            const response=await fetch(live?"/analysis/current":"/analysis/data?"+q,opt);
            const result=await response.json();
            if(task.signal.aborted)return;
            if(!response.ok){$("progress").textContent=result.message||"Не удалось получить выборку.";return;}
            if(!live)history.replaceState(null,"","/analysis"+(q.size?"?"+q:""));
            data=result;display();
        }catch{
            if(!task.signal.aborted){
                const retry=el("button","Повторить");retry.onclick=()=>refresh();
                $("progress").replaceChildren("Не удалось загрузить данные. ",retry);
            }
        }
    }
    function refresh(delay=0){
        controller?.abort();clearTimeout(timer);
        $("findings").hidden=true;$("recent").hidden=!live;form.hidden=live;
        tabs("sources",Number(live),i=>{
            live=!!i;topic=0;history.replaceState(null,"",live?"/analysis#current":"/analysis");refresh();
        });
        timer=setTimeout(run,delay);
    }
    $("every").onclick=()=>{form.querySelectorAll("input[type=checkbox]").forEach(x=>x.checked=false);refresh();};
    form.oninput=e=>refresh(e.target.name==="q"?300:0);
    form.onsubmit=e=>{e.preventDefault();refresh();};
    form.onreset=()=>refresh();
    $("export").onclick=()=>{
        const filters = live ? data.label : [...form.querySelectorAll("select, input[type=search]")]
            .filter(field => field.value)
            .map(field => field.parentElement.firstChild.textContent.trim() + ": " +
                (field.selectedOptions?.[0]?.textContent || field.value)).join(" / ");
        const table = [["Город","Объявления","Медиана на руки, ₽/мес.","Сумм","Удалённо","С известным форматом",
            "Источник","Даты выборки или расчёта","Охват","Фильтры","Нижний квартиль, ₽","Верхний квартиль, ₽",
            "Среди известных форматов удалённо, %","Время получения hh.ru"]];
        for (const r of data.rows) {
            const source = data.sources?.find(x => x.city === r.city);
            table.push([r.city,r.count,r.median,r.n,r.known ? r.remote : null,r.known,
                live ? "Подбор hh.ru и SuperJob" : "Архив hh.ru",live ? data.checked : r.dates.join(", "),
                live ? (!source || source.partial ? "Частичный" : "По запросу") : "Архив",
                filters || "Без фильтров",r.low,r.high,
                r.known ? (100*r.remote/r.known).toFixed(1).replace(".", ",") : null,source?.when]);
        }
        const cell = value => {
            const s = String(value ?? "");
            const safe = /^\s*[=+@-]/.test(s) ? "'" + s : s;
            return '"' + safe.replaceAll('"', '""') + '"';
        };
        const blob=new Blob(["\ufeff"+table.map(r=>r.map(cell).join(";")).join("\r\n")],{type:"text/csv;charset=utf-8"});
        const link=el("a");link.href=URL.createObjectURL(blob);link.download=live ? "WorkMetr-selection.csv" : "WorkMetr-archive.csv";link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),2000);
    };
    refresh();
})();
