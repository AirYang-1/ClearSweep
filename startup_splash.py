"""Build-time extension of PyInstaller's splash without editing its installation."""
from pathlib import Path
import json
from PyInstaller.building.splash import Splash
from app_meta import BUILD_FILE, THEMES, VERSION, read_build_info
from ui_strings import LANGUAGES


# The bootloader runs before Python and Qt. Embed a small, self-contained
# catalog instead of depending on a Qt translator or reading a second file.
CAPTIONS = {
    "subtitle": ("桌面软件管理", "桌面軟體管理", "App manager", "アプリ管理"),
    "initial": ("正在准备启动…", "正在準備啟動…", "Starting up…", "起動を準備中…"),
    "details": ("即将打开主界面，软件清单随后加载", "即將開啟主畫面，軟體清單隨後載入",
                "The app list will load after the window opens.", "画面を開いた後にアプリ一覧を読み込みます。"),
    "waiting": ("启动中，请稍候", "啟動中，請稍候", "Please wait", "しばらくお待ちください"),
    "files": ("正在准备运行文件…", "正在準備執行檔案…", "Preparing files…", "ファイルを準備中…"),
    "components": ("正在加载界面组件…", "正在載入介面元件…", "Loading interface components…", "画面の部品を読み込み中…"),
    "interface": ("正在构建主界面…", "正在建立主畫面…", "Building the interface…", "メイン画面を構築中…"),
    "window": ("正在显示主窗口…", "正在顯示主視窗…", "Opening the main window…", "メインウィンドウを表示中…"),
}


def caption_script():
    lines = []
    for key, labels in CAPTIONS.items():
        for language, text in zip(LANGUAGES, labels, strict=True):
            # Escape even Tcl metacharacters. All phrases fit in the Unicode BMP.
            escaped = "".join(f"\\u{ord(char):04x}" for char in text)
            lines.append(f'dict set ::cs_captions {language} {key} "{escaped}"')
    return "\n".join(lines) + "\n"

def theme_script(channel="development"):
    root=Path(__file__).parent
    palettes = ' '.join(
        t['id'] + ' {' + ' '.join((t['background'], t['accent'], t.get('text', '#E7DEEE'),
                                   t.get('muted', '#AEA3BC'), '#275353' if t.get('light') else '#FFFFFF')) + '}'
        for t in THEMES
    )
    alpha=json.loads((root/'startup_logo.json').read_text(encoding='ascii'))
    assert len(alpha)==3600 and all(type(v) is int and 0<=v<=255 for v in alpha)
    display_version = VERSION if channel == "release" else VERSION + " DEV"
    return ('set ::cs_version {' + display_version + '}\nset ::cs_themes {' + palettes + '}\nset ::cs_logo_alpha {'
            + ' '.join(map(str,alpha)) + '}\n' + caption_script()
            + (root/'startup_theme.tcl').read_text(encoding='utf-8'))


class ActivitySplash(Splash):
    def generate_script(self):
        script=super().generate_script()
        channel = read_build_info(Path(__file__).parent / BUILD_FILE)["channel"]
        custom=theme_script(channel)+'\n'+(Path(__file__).parent/'startup_activity.tcl').read_text(encoding='utf-8')
        # Finish painting before mapping the window, avoiding a magenta/old-theme flash.
        marker='\npack .root\n'
        assert marker in script,'PyInstaller splash template changed'
        script=script.replace(marker,'\n'+custom+'\npack .root\n',1)
        # PyInstaller 6.22.3 records character length in its splash header.
        # Tcl Unicode escapes keep that length equal to the encoded byte count.
        assert script.isascii(),'Splash scripts must use Tcl Unicode escapes'
        Path(self.script_name).write_text(script,encoding='utf-8')
        return script
