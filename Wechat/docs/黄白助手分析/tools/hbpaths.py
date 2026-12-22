"""Fixed locations of the 黄白助手 analysis folder. Scripts start with `from hbpaths import *`.
ROOT is this folder (docs/黄白助手分析 inside the wechatPro project); moving the folder needs no other change."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, 'tools'); EMU = os.path.join(TOOLS, 'emu'); STATIC = os.path.join(TOOLS, 'static')
DATA = os.path.join(ROOT, 'data'); DEC = os.path.join(DATA, 'dec'); CMP = os.path.join(DATA, 'compare')
PREFS = os.path.join(DATA, 'prefs'); DEVLOGS = os.path.join(DATA, 'devlogs')
PROJECT = os.path.abspath(os.path.join(ROOT, '..', '..'))
PLUGIN = os.path.join(PROJECT, 'projects/熊叔1_黄白', 'plugins', 'HBWechatHelper.dylib')
PYTHON = os.path.join(TOOLS, '.venv', 'bin', 'python')
__all__ = ['ROOT', 'TOOLS', 'EMU', 'STATIC', 'DATA', 'DEC', 'CMP', 'PREFS', 'DEVLOGS', 'PROJECT', 'PLUGIN', 'PYTHON']
