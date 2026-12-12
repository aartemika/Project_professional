(() => {
const form=document.querySelector('.city-start'),box=document.getElementById('city-brief');if(!form||!box)return;
const select=form.querySelector('select'),toggle=document.getElementById('profile-toggle'),details=document.getElementById('profile-details');let rows=null;
const slot=document.createElement('div');slot.className='profile-slot';form.before(slot);slot.append(form);
function measure(){const hidden=details.hidden;details.hidden=true;slot.style.height=form.getBoundingClientRect().height+'px';details.hidden=hidden;}
function setOpen(open){const before=form.getBoundingClientRect().height;details.hidden=!open;toggle.setAttribute('aria-expanded',String(open));toggle.textContent=open?'Скрыть показатели':'Показать показатели';form.classList.toggle('is-expanded',open);const after=form.getBoundingClientRect().height;if(!matchMedia('(prefers-reduced-motion: reduce)').matches){form.getAnimations().forEach(a=>a.cancel());form.animate([{height:before+'px'},{height:after+'px'}],{duration:240,easing:'cubic-bezier(.2,.7,.2,1)'});}}
function collapse(){if(!details.hidden)setOpen(false);}
toggle.addEventListener('click',()=>setOpen(details.hidden));
document.addEventListener('click',e=>{if(!slot.contains(e.target))collapse();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!details.hidden){collapse();toggle.focus({preventScroll:true});}});
measure();document.fonts.ready.then(measure);let width=slot.clientWidth;new ResizeObserver(()=>{if(slot.clientWidth!==width){width=slot.clientWidth;measure();}}).observe(slot);
select.addEventListener('change',collapse);
const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e;};
function render(){box.replaceChildren();if(!rows){box.append(node('p','Загружаем данные…'));return;}const row=rows.find(r=>r.city===select.value);if(!row){box.append(node('p','Нет данных по этому городу.'));return;}const dl=document.createElement('dl'),num=n=>new Intl.NumberFormat('ru-RU').format(n);for(const [label,value] of [['Вакансий в выборке',num(row.count)],['Обычная зарплата',row.salary==null?'Нет данных':num(row.salary)+' ₽'],['Удалённая работа',row.remote==null?'Нет данных':num(row.remote)+'%']]){const group=node('div',''),dt=node('dt',label),dd=node('dd',value);dt.className='profile-sr-label';group.title=label;group.append(dt,dd);dl.append(group);}box.append(dl);}
select.addEventListener('change',render);render();fetch('/navigator/data',{headers:{Accept:'application/json'}}).then(r=>{if(!r.ok)throw Error();return r.json();}).then(data=>{rows=data;render();}).catch(()=>{box.replaceChildren(node('p','Сводка временно недоступна. Полный анализ можно открыть ниже.'));});
})();