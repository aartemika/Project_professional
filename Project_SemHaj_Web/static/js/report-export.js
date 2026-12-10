/* Снимок текущего результата: страницы A4, без пересчёта данных. */
(() => {
  const button=document.getElementById('download-report');if(!button)return;
  const visible=e=>e&&!e.closest('[hidden]')&&e.getClientRects().length>0;
  async function snapshot(){
    if(typeof html2canvas!=='function')throw Error('Не загрузился модуль снимка. Обновите страницу.');
    const source=document.querySelector('main'),root=document.createElement('main');root.className=source.className;
    const analysisMode=document.getElementById('rating-data').dataset.section==='analysis';
    const sections=analysisMode?Array.from(document.querySelectorAll('.city-report,#prof-box')).filter(visible):Array.from(document.querySelectorAll('#verdict,.nv-rank-head,#ranking,#compare-box')).filter(visible);
    if(!sections.length)throw Error('Сначала дождитесь результата.');
    const note=document.getElementById("data-source-note");if(note)root.append(note.cloneNode(true));
    sections.forEach(section=>root.append(section.cloneNode(true)));
    root.id='report-snapshot';root.classList.add('report-snapshot');
    root.querySelectorAll('[hidden],script,.nv-report-toolbar,.nv-how,.nv-hint,#compare-btn,.nv-modes,.nv-views').forEach(e=>e.remove());
    root.querySelectorAll('button,input[type="checkbox"]').forEach(e=>e.remove());
    // Replace editable fields with their currently selected values.
    root.querySelectorAll('select,input:not([type="range"])').forEach(e=>{
      const value=document.createElement('div');value.className='report-field-value';value.textContent=e.tagName==='SELECT'?e.selectedOptions[0]?.textContent:e.value;e.replaceWith(value);
    });
    root.querySelectorAll('input[type="range"],.nv-scale').forEach(e=>e.remove());
    const active=document.querySelector('.nv-modes button.active'),analysis=document.getElementById('rating-data').dataset.section==='analysis';
    const brand=document.createElement('div');brand.className='report-brand';brand.textContent='WorkMetr · '+(analysis?'Отчёт по рынку труда':active?.childNodes[0]?.textContent.trim()||'Подбор города');root.prepend(brand);
    const stamp=document.createElement('p');stamp.className='report-date';stamp.textContent='Снимок результата · '+new Date().toLocaleString('ru-RU');root.append(stamp);
    document.body.append(root);
    try{
      await document.fonts.ready;
      const bounds=root.getBoundingClientRect(),intervals=[];
      root.querySelectorAll('tr,.city-conditions,.city-report-metrics > div,.nv-weight,.rank > li,h1,h2,h3,h4,p').forEach(e=>{
        const r=e.getBoundingClientRect();if(r.height>0)intervals.push([r.top-bounds.top,r.bottom-bounds.top]);
      });
      const breaks=[0,...intervals.flat()].filter(y=>y>=0 && !intervals.some(([a,b])=>y>a+1 && y<b-1));
      const canvas=await html2canvas(root,{scale:1.5,backgroundColor:'#f5f5f7',logging:false,windowWidth:1200,scrollX:0,scrollY:0,onclone:doc=>{
        const clone=doc.getElementById('report-snapshot');clone.style.position='absolute';clone.style.left='0';clone.style.top='0';
      }});
      canvas.reportBreaks=breaks.map(y=>Math.round(y*1.5));return canvas;
    }finally{root.remove();}
  }
  function a4Pages(canvas){
    const W=1654,H=2339,M=85,HEADER=60,FOOTER=55,scale=(W-2*M)/canvas.width;
    const capacity=Math.floor((H-2*M-HEADER-FOOTER)/scale),pages=[];let start=0;
    while(start<canvas.height){
      const limit=Math.min(start+capacity,canvas.height);
      const candidates=(canvas.reportBreaks||[]).filter(y=>y>start+capacity*.45 && y<=limit);
      const end=limit===canvas.height?limit:(candidates.length?Math.max(...candidates):limit);
      const page=document.createElement('canvas');page.width=W;page.height=H;
      const ctx=page.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,W,H);
      ctx.fillStyle='#386e73';ctx.font='600 25px Onest, Arial, sans-serif';ctx.fillText('WorkMetr',M,M+24);
      ctx.drawImage(canvas,0,start,canvas.width,end-start,M,M+HEADER,W-2*M,(end-start)*scale);
      pages.push(page);start=end;
    }
    pages.forEach((page,i)=>{const ctx=page.getContext('2d');ctx.fillStyle='#60747b';ctx.font='400 20px Onest, Arial, sans-serif';ctx.fillText('WorkMetr · '+(i+1)+' / '+pages.length,M,H-M);});return pages;
  }
  function pdfFromPages(pages){
  const enc=new TextEncoder(),objects=[];
  const ascii=s=>enc.encode(s),join=parts=>{const out=new Uint8Array(parts.reduce((n,p)=>n+p.length,0));let at=0;parts.forEach(p=>{out.set(p,at);at+=p.length;});return out;};
  const stream=(dictionary,data)=>join([ascii('<< '+dictionary+' /Length '+data.length+' >>\nstream\n'),data,ascii('\nendstream')]);
  objects.push(ascii('<< /Type /Catalog /Pages 2 0 R >>'));
  objects.push(ascii('<< /Type /Pages /Count '+pages.length+' /Kids [ '+pages.map((_,i)=>(3+i*3)+' 0 R').join(' ')+' ] >>'));
  pages.forEach((page,i)=>{
    const id=3+i*3,raw=atob(page.toDataURL('image/jpeg',.95).split(',')[1]),bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));
    objects.push(ascii('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.276 841.890] /Resources << /XObject << /Result '+(id+2)+' 0 R >> >> /Contents '+(id+1)+' 0 R >>'));
    objects.push(stream('',ascii('q\n595.276 0 0 841.890 0 0 cm\n/Result Do\nQ')));
    objects.push(stream('/Type /XObject /Subtype /Image /Width '+page.width+' /Height '+page.height+' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode',bytes));
  });
  const chunks=[ascii('%PDF-1.4\n% WorkMetr report\n')],offsets=[0];let offset=chunks[0].length;
  objects.forEach((obj,i)=>{const chunk=join([ascii((i+1)+' 0 obj\n'),obj,ascii('\nendobj\n')]);offsets.push(offset);chunks.push(chunk);offset+=chunk.length;});
  const xref=offset;
  chunks.push(ascii('xref\n0 '+(objects.length+1)+'\n0000000000 65535 f \n'+offsets.slice(1).map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size '+(objects.length+1)+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n'));
  return new Blob(chunks,{type:'application/pdf'});
}

  function clearPreview(){document.getElementById('report-preview')?.remove();document.getElementById('report-status').textContent='';}
  document.querySelector('main').addEventListener('change',clearPreview);
  document.querySelectorAll('.nv-modes button,.nv-views button').forEach(el=>el.addEventListener('click',clearPreview));
  button.addEventListener('click',async()=>{
    const status=document.getElementById('report-status');button.disabled=true;status.textContent='Создаём снимок результата…';
    try{
      const analysis=document.getElementById('rating-data').dataset.section==='analysis';
      if(analysis && !Array.from(document.querySelectorAll('.city-report,.profession-results')).some(visible))throw Error('Сначала выберите город или сферу.');
      const canvas=await snapshot(),pages=a4Pages(canvas);
      document.getElementById('report-preview')?.remove();
      const preview=document.createElement('details');preview.id='report-preview';
      const summary=document.createElement('summary');summary.textContent='Посмотреть страницы отчёта ('+pages.length+')';preview.append(summary);
      const sheets=document.createElement('div');sheets.className='report-preview-sheets';
      pages.forEach((page,i)=>{const img=document.createElement('img');img.src=page.toDataURL('image/png');img.alt='Отчёт, лист '+(i+1)+' из '+pages.length;sheets.append(img);});
      preview.append(sheets);button.closest('.nv-report-toolbar').append(preview);
      const blob=pdfFromPages(pages);
      if(!blob)throw Error('Не удалось создать PDF. Попробуйте ещё раз.');
      const pdfData=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('Не удалось подготовить PDF.'));reader.readAsDataURL(blob);});
      const again=document.createElement('a');again.className='report-pdf-download';again.textContent='Скачать этот PDF';again.href=pdfData;again.download='WorkMetr-report.pdf';preview.append(again);
      const link=document.createElement('a'),url=URL.createObjectURL(blob);
      link.href=url;link.download='WorkMetr-A4-'+new Date().toISOString().slice(0,10)+'.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(url),15000);
      status.textContent='Сохранён PDF · листов А4: '+pages.length;
    }catch(e){status.textContent=e.message;}finally{button.disabled=false;}
  });
})();
