import sys, threading, logging
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path('../qa-tools').resolve())]
from main import create_app
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
logging.getLogger("werkzeug").setLevel(logging.ERROR)
app=create_app()
server=make_server("127.0.0.1",0,app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
out=Path('../qa-results')
with sync_playwright() as pw:
 b=pw.chromium.launch(channel="msedge",headless=True)
 p=b.new_page()
 p.set_default_timeout(5000)
 p.on('pageerror',lambda e:print("JS error",e))
 def click(sel):p.locator(sel).first.click()
 def save(name):p.screenshot(path=str(out/f'{name}.png'))
 def overflow():
    return p.evaluate("document.documentElement.scrollWidth>innerWidth+1&&[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,4).map(e=>[e.tagName,e.id,e.className])")
 for i,path in enumerate(['/','/analysis','/navigator','/navigator?mode=business','/live-vacancies','/analysis?view=city','/analytics','/help','/contacts','/competition','/vacancies','/login']):
    r=p.goto(base+path,timeout=45000)
    print(path,r.status)
    if i==1:p.wait_for_selector('#plot h3')
    for w in [1920,1440,1024,768,390,360]:
        p.set_viewport_size(dict(width=w,height=950))
        p.wait_for_timeout(120)
        if overflow():print('overflow',w,overflow())
        if i<5 or w in (360,1440):save(f'{i}-{w}')
    if i==0:
        click('.sky-menu')
        assert p.locator('#site-links').is_visible()
        click('.sky-menu')
        for width in [360,1440]:
            p.set_viewport_size(dict(width=width,height=950))
            p.locator('#map').evaluate("e=>e.scrollIntoView()")
            p.wait_for_timeout(500)
            save('map'+str(width))
        p.locator('#city-map path[role=button]').first.press('Enter')
        click('#layers button:nth-child(3)')
        click('.map-links button')
        click('#place-list button[aria-pressed=false]')
        click('.map-links button')
        p.wait_for_selector('#plot h3')
        assert p.locator('#filters input:checked').count()==2
        p.goto(base+'/')
        click('#layers button:nth-child(3)')
        click('#place-list button:nth-child(2)')
        assert p.locator('#city-panel h3').inner_text() in p.locator('#place-list button[aria-pressed=true]').inner_text()
        click('#city-panel a')
        p.wait_for_selector("#plot h3")
        assert p.locator('#filters input:checked').count()==1
    if i==1:
        for width in [360,1440]:
            p.set_viewport_size(dict(width=width,height=950))
            p.locator('#findings').evaluate("e=>e.scrollIntoView()")
            p.wait_for_timeout(450)
            save('analysis'+str(width))
        p.fill('[name=q]','кассир')
        p.wait_for_selector('#plot h3:visible')
        p.select_option('[name=exp]',label='Без опыта')
        p.wait_for_selector('#findings:visible')
        for index in (2,3,4):
            click(f'#topics button:nth-child({index})')
            save('plot'+str(index))
            for w in [390,768,1024,1440,1920,360]:
                p.set_viewport_size(dict(width=w,height=950))
                if overflow():print("plot overflow",w,index,overflow())
            if overflow():print("plot overflow",index,overflow())
        with p.expect_download() as dl:click('#export')
        assert dl.value.path().stat().st_size>100
    if i==2:
        p.fill('#direction-query','юрист в банке')
        p.wait_for_selector('#direction-tags:not([hidden])',timeout=20000)
        print(p.locator('#direction-tags').inner_text()[:100])
        click('#job-prefs button[value=REMOTE]')
        click('#pref-toggle')
        p.fill('#skill-text','Excel')
        p.press('#skill-text','Enter')
        assert 'Excel' in p.locator('#skill-tags').inner_text()
    if i==3:
        click('#hire-add')
        assert p.locator('.hire-role').count()==2
        save('multi')
        p.locator('.hire-qty').first.fill('3')
        print('Team',p.locator('#hire-total').inner_text())
 b.close()
