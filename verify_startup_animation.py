"""Run the actual bootloader Tcl canvas/event loop and its IPC stage updates."""
from pathlib import Path
import json, socket, time
import tkinter as tk
from startup_splash import ActivitySplash
from app_meta import THEMES

base=Path(__file__).parent;out=base/'startup-verification'/'activity';out.mkdir(parents=True,exist_ok=True)
splash=object.__new__(ActivitySplash)
splash.text_pos=None;splash.always_on_top=False;splash.minify_script=True;splash.script_name=str(out/'tested-script.tcl')
script=splash.generate_script()
root=tk.Tk();root.withdraw()
root.tk.call('set','_image_data',(base/'startup.png').read_bytes())
root.tk.eval(script);root.deiconify()
canvas='.root.canvas'
def advance(ms):
    deadline=time.monotonic()+ms/1000
    while time.monotonic()<deadline:root.update();time.sleep(.01)
def item_option(tag,option):return root.tk.call(canvas,'itemcget',tag,'-'+option)
def colors():return [item_option('csDot'+str(i),'fill') for i in range(3)]
frames=[]
deadline=time.monotonic()+1.5
while time.monotonic()<deadline and len({tuple(f) for f in frames})<3:
    advance(25);current=colors()
    if not frames or current!=frames[-1]:frames.append(current)
assert len({tuple(f) for f in frames})==3,frames
assert all(root.tk.call(canvas,'type','csDot'+str(i))=='oval' for i in range(3))
assert not root.tk.call(canvas,'find','withtag','csProgress'),'A completion bar is still present'
theme_results=[]
probe=next(i for i,a in enumerate(json.loads((base/'startup_logo.json').read_text())) if a==255)
for theme in THEMES+[dict(id='smoke',background='#101013',accent='#23C6AB')]:
    settings=out/'theme.json';settings.write_text(json.dumps(dict(themeId=theme['id'],accentColor=theme['accent'],windowOpacity=.82,windowGeometry=dict(x=10,y=20,width=1120,height=700),animationsEnabled=False)),encoding='utf-8')
    root.tk.call('cs_apply_theme',str(settings));advance(160)
    assert root.tk.getvar('cs_background')==theme['background']
    assert root.tk.getvar('cs_accent')==theme['accent']
    assert item_option('csBackdrop','fill')==theme['background']
    theme_results.append(dict(id=theme['id'],accent=theme['accent'],logoPixel=list(root.tk.call('csLogoImage','get',probe%60,probe//60))))
assert len({tuple(item['logoPixel']) for item in theme_results})==7,'Logo tint did not follow themes/custom accents'
for damaged in ['{"themeId":"jade"',json.dumps({'themeId':'[set ::cs_injected 1]','accentColor':'invalid'}),'x'*65537]:
    settings.write_text(damaged,encoding='utf-8');root.tk.call('cs_apply_theme',str(settings))
    assert root.tk.getvar('cs_theme_id')=='smoke' and root.tk.getvar('cs_accent')=='#B66BFF'
assert not root.tk.call('info','exists','cs_injected'),'Settings were evaluated as code'
port=int(root.tk.getvar('env(_PYI_SPLASH_IPC)'))
client=socket.create_connection(('127.0.0.1',port),timeout=2)
def update(value):
    client.sendall(('update_text('+value+')\r').encode('utf-8'));advance(80)
    return item_option('csStage','text')
stages=[update('PySide6/QtCore.dll'),update('cs:components'),update('cs:interface'),update('cs:window')]
assert stages==['正在准备运行文件…','正在加载界面组件…','正在构建主界面…','正在显示主窗口…'],stages
assert update('late-file.dll')==stages[-1],'A late extraction update replaced the real application stage'
# Unregister handlers before closing the test socket; production uses its normal exit command.
root.tk.eval('foreach ch [chan names sock*] {catch {fileevent $ch readable {}};catch {close $ch}}')
client.close();root.destroy()
report=dict(animationFrames=frames,threeDistinctFrames=True,percentageBar=False,stages=stages,realIpcVerified=True,lateUpdateIgnored=True,themes=theme_results,invalidThemeFallsBack=True)
(out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=True))
