"""Build-time extension of PyInstaller's splash without editing its installation."""
from pathlib import Path
import json
from PyInstaller.building.splash import Splash
from app_meta import THEMES

def theme_script():
    root=Path(__file__).parent
    palettes=' '.join(t['id']+' {'+t['background']+' '+t['accent']+'}' for t in THEMES)
    alpha=json.loads((root/'startup_logo.json').read_text(encoding='ascii'))
    assert len(alpha)==3600 and all(type(v) is int and 0<=v<=255 for v in alpha)
    return 'set ::cs_themes {'+palettes+'}\nset ::cs_logo_alpha {'+' '.join(map(str,alpha))+'}\n'+(root/'startup_theme.tcl').read_text(encoding='utf-8')


class ActivitySplash(Splash):
    def generate_script(self):
        script=super().generate_script()
        custom=theme_script()+'\n'+(Path(__file__).parent/'startup_activity.tcl').read_text(encoding='utf-8')
        # Finish painting before mapping the window, avoiding a magenta/old-theme flash.
        marker='\npack .root\n'
        assert marker in script,'PyInstaller splash template changed'
        script=script.replace(marker,'\n'+custom+'\npack .root\n',1)
        # PyInstaller 6.22.3 records character length in its splash header.
        # Tcl Unicode escapes keep that length equal to the encoded byte count.
        assert script.isascii(),'Splash scripts must use Tcl Unicode escapes'
        Path(self.script_name).write_text(script,encoding='utf-8')
        return script
