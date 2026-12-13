"""Run the actual bootloader Tcl canvas/event loop and its IPC stage updates."""
from pathlib import Path
import json, socket, time
import tkinter as tk
from PySide6.QtCore import QCoreApplication
from appearance import Appearance
from startup_splash import ActivitySplash, CAPTIONS, LANGUAGES
from app_meta import THEMES, VERSION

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
assert item_option('csMainTitle','text') == 'ClearSweep'
assert item_option('csSubtitle','text').endswith('v' + VERSION)
edge_items = root.tk.call(canvas, 'find', 'withtag', 'csEdgeGlow')


def edge_positions():
    return [root.tk.call(canvas,'coords',item) for item in edge_items if item_option(item,'state') == 'normal']


root.tk.call('cs_start_edge')
advance(130)
edge_start = edge_positions()
advance(150)
edge_end = edge_positions()
assert edge_start and edge_end and edge_start != edge_end, 'The edge highlight did not move'
theme_results=[]
probe=next(i for i,a in enumerate(json.loads((base/'startup_logo.json').read_text())) if a==255)
logo_x, logo_y = probe % 60, probe // 60
for theme in THEMES+[dict(id='smoke',background='#101013',accent='#23C6AB')]:
    settings=out/'theme.json';settings.write_text(json.dumps(dict(themeId=theme['id'],accentColor=theme['accent'],windowOpacity=.82,windowGeometry=dict(x=10,y=20,width=1120,height=700),animationsEnabled=False)),encoding='utf-8')
    root.tk.call('cs_apply_theme',str(settings));advance(160)
    assert root.tk.getvar('cs_background')==theme['background']
    assert root.tk.getvar('cs_accent')==theme['accent']
    assert root.tk.getvar('cs_primary')==theme['accent'], 'Legacy accent should also tint the logo'
    assert item_option('csBackdrop','fill')==theme['background']
    assert float(root.tk.getvar('cs_motion'))==0
    assert item_option('csMainTitle','fill') == theme.get('text','#E7DEEE')
    assert item_option('csSubtitle','fill') == theme.get('muted','#AEA3BC')
    assert item_option('csDetails','fill') == theme.get('muted','#AEA3BC')
    root.tk.call('cs_start_edge')
    assert not edge_positions(), 'Reduced motion left the edge animation active'
    theme_results.append(dict(id=theme['id'],accent=theme['accent'],logoPixel=list(root.tk.call('csLogoImage','get',logo_x,logo_y))))
assert len({tuple(item['logoPixel']) for item in theme_results})==len(THEMES)+1,'Logo tint did not follow themes/custom accents'
primary, glow = '#E48761', '#52B3EC'
settings.write_text(json.dumps(dict(themeId='smoke', primaryColors=dict(smoke=primary, jade='#41A7DF'),
                                   accentColor=glow, animationsEnabled=False)), encoding='utf-8')
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_primary') == primary and root.tk.getvar('cs_accent') == glow
foreground = root.tk.call('cs_blend', primary, '#FFFFFF', .25 * (1 - logo_y / 60))
expected_rgb = tuple(int(foreground[i:i+2], 16) for i in (1, 3, 5))
assert root.tk.call('csLogoImage', 'get', logo_x, logo_y) == expected_rgb
assert root.tk.getvar('cs_activity_colors')[0] == primary
assert root.tk.call('cs_background_at', 0) == root.tk.call('cs_blend', '#101013', glow, .157 * .7)

settings.write_text(json.dumps(dict(themeId='smoke', primaryColors={}, accentColor=glow)), encoding='utf-8')
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_primary') == '#B66BFF' and root.tk.getvar('cs_accent') == glow
assert root.tk.getvar('cs_theme_id') == 'custom'

settings.write_text(json.dumps(dict(themeId='smoke', primaryColors=dict(smoke=primary),
                                   accentColor='#B66BFF')), encoding='utf-8')
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_primary') == primary and root.tk.getvar('cs_accent') == primary

qt_app = QCoreApplication([])
settings.write_text('{}', encoding='utf-8')
preferences = Appearance(settings)
preferences.selectTheme('sand')
preferences.setThemeWallpaperEnabled(True)
preferences.setOption("wallpaper", r"C:\Fixture\{wallpaper} [set ::cs_injected 1].png")
assert preferences.setPrimaryColor(primary)
preferences.setOption("wallpaperStrength", .17)
preferences.save()
assert len(json.loads(settings.read_text(encoding="utf-8"))["themeWallpapers"]) == 2
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_theme_id') == 'custom'
assert root.tk.getvar('cs_background') == '#F3EBDE'
assert root.tk.getvar('cs_primary') == primary and root.tk.getvar('cs_accent') == primary
assert item_option('csMainTitle', 'fill') == '#292622'
assert preferences.setGlowColor(glow)
preferences.save()
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_primary') == primary and root.tk.getvar('cs_accent') == glow
preferences.selectTheme('sand')
preferences.save()
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_theme_id') == 'sand'
assert root.tk.getvar('cs_primary') == '#216168' and root.tk.getvar('cs_accent') == '#216168'
preferences.selectTheme('custom')
preferences.save()
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_primary') == primary and root.tk.getvar('cs_accent') == glow

settings.write_text(json.dumps(dict(glowEnabled=False,animationsEnabled=True)),encoding='utf-8')
root.tk.call('cs_apply_theme',str(settings))
root.tk.call('cs_start_edge')
assert not edge_positions(), 'Disabled glow left the edge animation active'
for damaged in ['{"themeId":"jade"', '{"themeId":"jade",}', '{"themeId":"jade","a":{"b":{"c":{}}}}',
                json.dumps({'themeId':'[set ::cs_injected 1]','accentColor':'invalid'}),'x'*65537]:
    settings.write_text(damaged,encoding='utf-8');root.tk.call('cs_apply_theme',str(settings))
    assert root.tk.getvar('cs_theme_id')=='smoke' and root.tk.getvar('cs_accent')=='#B66BFF'
settings.write_text(json.dumps(dict(language='[set ::cs_injected 1]')), encoding='utf-8')
root.tk.call('cs_apply_theme', str(settings))
assert root.tk.getvar('cs_language') == 'zh-CN'
assert not root.tk.call('info','exists','cs_injected'),'Settings were evaluated as code'
port=int(root.tk.getvar('env(_PYI_SPLASH_IPC)'))
client=socket.create_connection(('127.0.0.1',port),timeout=2)
def update(value):
    client.sendall(('update_text('+value+')\r').encode('utf-8'));advance(80)
    return item_option('csStage','text')
def check_caption(tag, text):
    assert item_option(tag, 'text') == text, (tag, item_option(tag, 'text'), text)
    x1, y1, x2, y2 = root.tk.call(canvas, 'bbox', tag)
    assert 0 < x1 < x2 <= 423 and 0 < y1 < y2 < 240, (tag, text, x1, y1, x2, y2)

for i, language in enumerate(LANGUAGES):
    settings.write_text(json.dumps(dict(language=language, themeId="sand", animationsEnabled=True)), encoding="utf-8")
    root.tk.call('set', 'cs_stage_key', 'initial')
    root.tk.call('set', 'cs_stage_rank', 0)
    root.tk.call('cs_apply_theme', str(settings))
    check_caption('csSubtitle', CAPTIONS['subtitle'][i] + '  ·  v' + VERSION)
    for tag, key in [('csDetails', 'details'), ('csWaiting', 'waiting'), ('csStage', 'initial')]:
        check_caption(tag, CAPTIONS[key][i])
    stages = []
    for key in ('files', 'components', 'interface', 'window'):
        stages.append(update('PySide6/QtCore.dll' if key == 'files' else 'cs:' + key))
        check_caption('csStage', CAPTIONS[key][i])
    assert update('late-file.dll') == stages[-1]
    if language == 'zh-CN':
        chinese_stages = stages
print("PASS: localized captions, bounds and stage IPC", LANGUAGES)
stages = chinese_stages
assert stages==['正在准备运行文件…','正在加载界面组件…','正在构建主界面…','正在显示主窗口…'],stages
assert edge_positions(), 'A genuine stage transition did not start the edge animation'
edge_started = root.tk.getvar('cs_edge_start')
assert update('late-file.dll')==CAPTIONS['window'][-1],'A late extraction update replaced the real application stage'
assert root.tk.getvar('cs_edge_start') == edge_started,'A late extraction update restarted the edge animation'
# Unregister handlers before closing the test socket; production uses its normal exit command.
root.tk.eval('foreach ch [chan names sock*] {catch {fileevent $ch readable {}};catch {close $ch}}')
client.close();root.destroy()
report=dict(animationFrames=frames,threeDistinctFrames=True,percentageBar=False,stages=stages,realIpcVerified=True,lateUpdateIgnored=True,themes=theme_results,invalidThemeFallsBack=True,edgeSweep=True,themeAwareText=True,independentPrimaryAndGlow=True,customThemeAndPresetVerified=True)
(out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=True))
