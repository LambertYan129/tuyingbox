from pathlib import Path
from importlib.util import find_spec
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

base=Path(SPECPATH)
playwright=Path(find_spec('playwright').origin).parent
analysis=Analysis(
    [str(base/'src'/'core.py')],pathex=[str(base/'src')],
    binaries=collect_dynamic_libs('pypdfium2_raw'),
    datas=[(str(playwright/'driver'),'playwright/driver')]+
          collect_data_files('pypdfium2', includes=['version.json'])+
          collect_data_files('pypdfium2_raw', includes=['version.json']),
    hiddenimports=collect_submodules('gallery_dl')+['socks'],
    excludes=['IPython','matplotlib','numpy','scipy','pandas','pytest','PySide6','PyQt6','tkinter','webview'],
)
archive=PYZ(analysis.pure)
core=EXE(archive,analysis.scripts,[('X utf8',None,'OPTION')],exclude_binaries=True,
         name='media-core',console=True,icon=str(base/'assets'/'app.ico'),upx=False)
release=COLLECT(core,analysis.binaries,analysis.datas,name='app',upx=False)
