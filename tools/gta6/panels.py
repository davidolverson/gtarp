"""Replay VI:MP LABUI messages through the production panel HTML in Chromium."""
from pathlib import Path
import json,sys,shutil
from playwright.sync_api import sync_playwright
messages={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if 'P6_OPERATOR_READY' in line: break
    if 'LABUI ' in line:
        data=json.loads(line.split('LABUI ',1)[1])
        messages[data['tag']]=data
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=shutil.which('chromium'))
    page=browser.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script('window.GetParentResourceName=()=>"citylab";window.calls=[];window.fetch=async url=>{calls.push(url);return new Response("ok")}')
    page.goto(Path('resources/[custom]/palm6_ui/web/index.html').resolve().as_uri())
    for size in [(1920,1080),(1280,720)]:
        page.set_viewport_size(dict(zip(('width','height'),size)))
        for tag,needle in [('gangs','$500'),('inventory','MDT Tablet'),('mdt','Harbor vehicle notice'),('economy','$500')]:
            page.evaluate('m=>window.postMessage(m,"*")',messages[tag])
            page.wait_for_selector('#overlay.is-visible',timeout=3000)
            assert needle in page.locator('#rows').inner_text(),tag
            if size[0]==1920: page.keyboard.press('Escape')
            else: page.locator('#close-button').click(timeout=3000)
            page.wait_for_selector('#overlay[aria-hidden=true]',state='attached',timeout=3000)
            print('PASS',size,tag)
    assert page.evaluate('calls')==['https://citylab/close']*8 and not errors,errors
    browser.close()
