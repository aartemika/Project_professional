/* Сравнение городов: спрос, медиана зарплаты, выбор города и переход к анализу. */
(() => {
 const host=document.getElementById('city-map');if(!host)return;
 const points=JSON.parse(document.getElementById('map-data').textContent),panel=document.getElementById('city-panel');
 const category=host.dataset.category||'',specialization=host.dataset.mode==='specialization';
 const select=document.getElementById('map-city'),buttons=[...document.querySelectorAll('[data-map-metric]')];
 const number=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0}).format(n),money=n=>number(n)+' ₽';
 const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
 if(!points.length){host.textContent='Данные выбранного источника пока не загружены.';panel.textContent='Выберите другой источник или дождитесь обновления.';buttons.forEach(b=>b.disabled=true);return;}
 let metric='demand',chosen=null,markers=[];
 const validSalary=p=>Number.isFinite(p.salary)&&p.salary_known>=30;
 const ranges=()=>{const values=points.filter(validSalary).map(p=>p.salary);return [Math.min(...values),Math.max(...values)];};
 const maxCount=Math.max(...points.map(p=>p.count),1),radius=p=>8+6*Math.sqrt(p.count/maxCount);
 const colors=['#cfe8f3','#8cc5dc','#4a9fc4','#2a78ab','#1c5489','#142f66'];
 const position=p=>metric==='salary'?(validSalary(p)?(p.salary-ranges()[0])/(ranges()[1]-ranges()[0]||1):null):p.count?Math.sqrt(p.count/maxCount):null;
 function color(p){const v=position(p);if(v===null)return '#aeb8bf';const index=Math.max(0,Math.min(colors.length-1,Math.round(v*(colors.length-1))));return colors[index];}
 const rad=Math.PI/180,n=(Math.sin(52*rad)+Math.sin(64*rad))/2,c=Math.cos(52*rad)**2+2*n*Math.sin(52*rad),rho=lat=>Math.sqrt(c-2*n*Math.sin(lat))/n;
 function project(lon,lat){const r=rho(lat*rad),theta=n*(lon*rad-100*rad);return L.latLng((rho(60*rad)-r*Math.cos(theta))*1000,r*Math.sin(theta)*1000);}
 const map=L.map(host,{crs:L.CRS.Simple,minZoom:-4,maxZoom:3,zoomSnap:.25,scrollWheelZoom:false,attributionControl:false});
 map.fitBounds(L.latLngBounds(points.map(p=>project(p.lon,p.lat))).pad(.4));
 function stat(label,value){const e=node('div');e.append(node('span',label),node('b',value));return e;}
 function show(p){
  panel.setAttribute('aria-live','polite');panel.replaceChildren(node('span',category||'Все профессиональные сферы','map-selection-label'),node('h3',p.city));
  const stats=node('div',undefined,'sc-panel-stats');stats.append(stat('Вакансий в выборке',number(p.count)),stat('Обычная зарплата',Number.isFinite(p.salary)?money(p.salary):(p.typical||'Нет данных')));panel.append(stats);
  if(specialization)panel.append(node('p','Доля выбранной сферы среди вакансий города: '+String(p.share).replace('.',',')+'%.','map-city-share'));
  if(p.count===0)panel.append(node('p','В выбранной сфере вакансий в этой выборке не найдено.','map-data-note'));
  else if(!validSalary(p))panel.append(node('p','Недостаточно зарплатных данных для сравнения по цвету карты.','map-data-note'));
  else panel.append(node('p','Предложений с зарплатой: '+number(p.salary_known)+'.','map-data-note'));
  const actions=node('div',undefined,'sc-panel-actions'),analysis=node('a','Анализ города →','sc-btn-small'),pick=node('a','Подобрать город','sc-btn-small sc-btn-small-ghost');
  analysis.href='/analysis?view=city&a='+encodeURIComponent(p.city);pick.href='/navigator'+(category?'?category='+encodeURIComponent(category):'');actions.append(analysis,pick);panel.append(actions);
 }
 function choose(marker,p){chosen=p;markers.forEach(([m,q])=>{m.setStyle({weight:q.city===p.city?4:2,color:q.city===p.city?'#203344':'#fff'});m.setRadius(radius(q)+(q.city===p.city?1:0));const e=m.getElement();if(e)e.setAttribute('aria-pressed',String(q.city===p.city));});marker.bringToFront();show(p);if(select)select.value=p.city;}
 markers=[...points].sort((a,b)=>b.count-a.count).map(p=>{
  const marker=L.circleMarker(project(p.lon,p.lat),{radius:radius(p),weight:2,color:'#fff',fillColor:color(p),fillOpacity:1}).addTo(map);
  marker.on('click',()=>choose(marker,p));const e=marker.getElement();if(e){e.setAttribute('role','button');e.setAttribute('tabindex','0');e.setAttribute('aria-label',p.city);e.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();choose(marker,p);}});}return [marker,p];
 });
 const legend=L.control({position:'bottomleft'});let legendBody;
 legend.onAdd=()=>{const box=L.DomUtil.create('div','map-legend');L.DomEvent.disableClickPropagation(box);legendBody=node('div');box.append(legendBody);return box;};legend.addTo(map);
 function render(){
  host.dataset.metric=metric;
  buttons.forEach(b=>{b.classList.toggle('active',b.dataset.mapMetric===metric);b.setAttribute('aria-pressed',String(b.dataset.mapMetric===metric));});
  markers.forEach(([marker,p])=>{marker.setStyle({fillColor:color(p)});const tip=node('div',undefined,'sc-map-tooltip-content');tip.append(node('b',p.city),node('span',metric==='salary'?(validSalary(p)?money(p.salary):'Мало зарплатных данных'):p.vacancies));marker.unbindTooltip().bindTooltip(tip,{direction:'top',offset:[0,-12],className:'map-tooltip sc-map-tooltip',opacity:1});});
  legendBody.replaceChildren(node('b',metric==='salary'?'Обычная зарплата':'Количество вакансий'));
  const bar=node('div',undefined,'map-legend-bar');bar.style.background='linear-gradient(to right,'+colors.join(',')+')';const scale=node('div',undefined,'map-legend-scale');
  const [low,high]=ranges();scale.append(node('span',metric==='salary'&&Number.isFinite(low)?money(low):'меньше'),node('span',metric==='salary'&&Number.isFinite(high)?money(high):'больше'));legendBody.append(bar,scale,node('span','Размер точки - число вакансий','map-legend-title'));if(metric==='salary')legendBody.append(node('small','Серый цвет - меньше 30 известных зарплат.'));
  if(select){const previous=chosen?.city;select.replaceChildren();[...points].sort((a,b)=>(metric==='salary'?(validSalary(b)?b.salary:-1)-(validSalary(a)?a.salary:-1):b.count-a.count)||a.city.localeCompare(b.city)).forEach(p=>{const option=node('option',p.city+' · '+(metric==='salary'?(validSalary(p)?money(p.salary):'мало данных'):p.vacancies));option.value=p.city;select.append(option);});if(previous)select.value=previous;}
  if(metric==='salary'&&!points.some(validSalary)){legendBody.replaceChildren(node('b','Мало зарплатных данных'),node('small','Для сравнения нужно не меньше 30 известных зарплат в городе.'));}
  const caption=document.getElementById('map-metric-note');if(caption)caption.textContent=metric==='salary'?(points.some(validSalary)?'Медиана предлагаемых зарплат. Для сравнения нужно не меньше 30 известных значений.':'По этой сфере недостаточно известных зарплат для сравнения городов.'):'Размер и цвет показывают, где больше вакансий выбранной сферы в этой выборке.';
 }
 buttons.forEach(b=>b.addEventListener('click',()=>{metric=b.dataset.mapMetric;render();}));
 if(select)select.addEventListener('change',()=>{const entry=markers.find(([,p])=>p.city===select.value);if(entry)choose(...entry);});
 render();choose(...markers[0]);
 fetch(host.dataset.outline).then(r=>{if(!r.ok)throw Error();return r.json();}).then(data=>{const shape=L.geoJSON(data,{interactive:false,coordsToLatLng:co=>project(co[0],co[1]),style:{className:'country',color:'#cbd5e1',weight:1,fillColor:'#e2e8f0',fillOpacity:1}}).addTo(map).bringToBack();map.fitBounds(shape.getBounds(),{padding:[12,12],animate:false});}).catch(()=>{});
 if(window.ResizeObserver)new ResizeObserver(()=>map.invalidateSize({pan:false})).observe(host);
})();
