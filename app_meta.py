VERSION = '2.2.0'
APP_NAME = 'ClearSweep'
BUILD_FILE = "build-info.json"
DEV_MARKER = "ClearSweep.Development"


def read_build_info(path):
    """Channel metadata only describes a build. It never proves authenticity."""
    import json
    import re
    info = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(info, dict) or info.get("version") != VERSION
            or info.get("channel") not in ("development", "release")
            or type(info.get("dirty")) is not bool or not isinstance(info.get("revision"), str)
            or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})?", info["revision"])):
        raise ValueError("Invalid build identity")
    return info


def running_build():
    import sys
    from pathlib import Path
    # Never pick up a previous local package's metadata while running source.
    if not getattr(sys, "frozen", False):
        return dict(version=VERSION, channel="source", revision="", dirty=False)
    try:
        return read_build_info(Path(sys._MEIPASS) / BUILD_FILE)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return dict(version=VERSION, channel="unknown", revision="", dirty=False)


THEMES = [
    dict(id='smoke', name='烟黑紫', description='烟黑玻璃 · 柔紫光晕', accent='#B66BFF', background='#101013', sidebar='#151518', panel='#1D1D22'),
    dict(id='ice', name='冰川蓝', description='冷灰面板 · 冰蓝高光', accent='#76BAFF', background='#10141A', sidebar='#141A22', panel='#1A222D'),
    dict(id='jade', name='深林青', description='深绿灰调 · 清透青光', accent='#6BDCC0', background='#101715', sidebar='#141D19', panel='#1B2722'),
    dict(id='amber', name='琥珀金', description='暖炭黑 · 琥珀微光', accent='#E9B76D', background='#171410', sidebar='#1D1914', panel='#28221B'),
    dict(id='rose', name='玫瑰粉', description='深玫瑰灰 · 柔粉边光', accent='#ED95BC', background='#181217', sidebar='#1E171D', panel='#292029'),
    dict(id='graphite', name='石墨银', description='中性石墨 · 银白细光', accent='#C2CAD8', background='#131416', sidebar='#191A1D', panel='#222429'),
    dict(id='cinnabar', name='曜石朱红', description='曜石暗底 · 鲜明朱红', accent='#FF5A4C', background='#160D0F', sidebar='#1D1013', panel='#2B191B'),
    dict(id='lime', name='极夜荧绿', description='近黑底色 · 黄绿高光', accent='#C0EF52', background='#0E1408', sidebar='#151D0B', panel='#1D2911',
         muted='#C2CBB3', line='#3B4B29', focus='#E6FFAB'),
    dict(id='sand', name='浅砂青墨', description='暖砂浅底 · 深青描边', accent='#216168', background='#F3EBDE', sidebar='#EBE2D4', panel='#FFFAF2',
         light=True, text='#292622', muted='#575249', line='#C8BAA9', focus='#174D56'),
]
