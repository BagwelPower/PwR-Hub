# PyInstaller tarifi.
#
#   pyinstaller pwrhub.spec                  -> dist/PwRHub.exe   (tek dosya, taşınabilir)
#   set PWRHUB_ONEDIR=1 & pyinstaller ...    -> dist/PwRHub/      (klasör; kurulum sihirbazı için)
#
# Klasör sürümü her açılışta kendini geçici klasöre açmadığı için çok daha
# hızlı başlar; kurulum sihirbazı bunu kullanır.

import os
import re
from pathlib import Path

ONEDIR = os.environ.get("PWRHUB_ONEDIR") == "1"
VERSION = re.search(r'__version__ = "([^"]+)"', Path("pwrhub/__init__.py").read_text()).group(1)

# Windows'ta dosyaya sağ tık > Özellikler > Ayrıntılar'da görünen bilgiler
numbers = tuple(([int(n) for n in re.findall(r"\d+", VERSION)] + [0, 0, 0, 0])[:4])
Path("build").mkdir(exist_ok=True)
Path("build/version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041f04b0', [
      StringStruct('CompanyName', 'BagwelPower'),
      StringStruct('FileDescription', 'PwR Hub - oyun başlatıcısı ve performans izleyici'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'PwRHub'),
      StringStruct('LegalCopyright', 'MIT lisansı'),
      StringStruct('OriginalFilename', 'PwRHub.exe'),
      StringStruct('ProductName', 'PwR Hub'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x041f, 1200])])
  ]
)
""", encoding="utf-8")

a = Analysis(
    ["pwrhub/__main__.py"],
    pathex=["."],
    # Logo dosyaları paketin içinde `pwrhub/assets` olarak yer alır.
    # FPS ölçümü için PresentMon (derlemede indirilir; yoksa FPS ölçümü kapalı kalır).
    datas=[("pwrhub/assets", "pwrhub/assets")] + (
        [("pwrhub/tools", "pwrhub/tools")] if Path("pwrhub/tools/PresentMon.exe").is_file() else []),
    # Kullanılmayan büyük Qt parçaları pakete girmesin (dosya küçük kalsın).
    excludes=[
        "tkinter", "unittest", "pydoc", "PySide6.QtQml",
        "PySide6.QtQuick", "PySide6.QtOpenGL", "PySide6.QtPdf", "PySide6.QtSql",
        "PySide6.QtTest", "PySide6.QtDBus", "PySide6.QtDesigner", "PySide6.QtHelp",
        "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtPrintSupport",
    ],
)
pyz = PYZ(a.pure)
common = dict(
    name="PwRHub",
    icon="pwrhub/assets/pwrhub.ico",
    version="build/version_info.txt",
    console=False,          # siyah konsol penceresi açılmasın
    upx=False,              # sıkıştırma virüs programlarını yanıltabiliyor
)
if ONEDIR:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, **common)
    coll = COLLECT(exe, a.binaries, a.datas, name="PwRHub", upx=False)
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, **common)
