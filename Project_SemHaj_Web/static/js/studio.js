/* Navigation and map react to their real container; no decorative loading animations. */
(() => {
 const toggle=document.querySelector('.mobile-menu-toggle'),nav=document.getElementById('site-navigation');
 if(toggle&&nav){document.documentElement.classList.add('js-mobile-nav');
  const setOpen=value=>{nav.classList.toggle('is-open',value);toggle.setAttribute('aria-expanded',String(value));toggle.setAttribute('aria-label',value?'Закрыть меню':'Открыть меню');};
  toggle.addEventListener('click',()=>setOpen(toggle.getAttribute('aria-expanded')!=='true'));
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&toggle.getAttribute('aria-expanded')==='true'){setOpen(false);toggle.focus();}});
  document.addEventListener('click',e=>{if(!e.target.closest('body > header'))setOpen(false);});
  nav.querySelectorAll('a').forEach(a=>{if(new URL(a.href,location.href).pathname===location.pathname)a.setAttribute('aria-current','page');});
  window.matchMedia('(min-width:1101px)').addEventListener('change',()=>setOpen(false));
 }
 const source=document.querySelector('.data-source-panel'),hero=document.querySelector('.sc-hero'),title=document.querySelector('main > h1');
 if(source){if(hero)hero.after(source);else if(title)title.after(source);}
 const legend=document.querySelector('.map-legend');
 if(legend){const details=document.createElement('details'),summary=document.createElement('summary');details.className='studio-map-key';summary.textContent='Как читать карту';details.append(summary);while(legend.firstChild)details.append(legend.firstChild);legend.append(details);const small=matchMedia('(max-width:767px)');const sync=()=>{details.open=!small.matches;};sync();small.addEventListener('change',sync);}
})();
