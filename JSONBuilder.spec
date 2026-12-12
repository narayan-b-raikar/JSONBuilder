# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: the portable JSON Builder in ONE folder  dist\JSONBuilder\
#   python -m PyInstaller --noconfirm --clean JSONBuilder.spec        (see build_exe.bat)
# The locale folder (translations) is placed next to JSONBuilder.exe, where the program looks for them.
import os

root = os.path.abspath(SPECPATH)
datas, binaries, hiddenimports = [], [], []
try:
    from PyInstaller.utils.hooks import collect_all
    for module in ("accessible_output2", "libloader", "platform_utils"):
        try:
            d, b, h = collect_all(module)
            datas += d
            binaries += b
            hiddenimports += h
        except Exception:
            pass
except Exception:
    pass

# Version information of JSONBuilder.exe: the same product name and version as the installer (code signing
# requires it). The version comes from jsb\__init__.py.
import re
with open(os.path.join(root, "jsb", "__init__.py"), encoding="utf-8") as f:
    VERSION = re.search(r'VERSION\s*=\s*"([^"]+)"', f.read()).group(1)
numbers = tuple(([int(p) for p in VERSION.split(".") if p.isdigit()] + [0, 0, 0, 0])[:4])
versionFile = os.path.join(root, "build", "version_info.txt")
os.makedirs(os.path.dirname(versionFile), exist_ok=True)
with open(versionFile, "w", encoding="utf-8") as f:
    f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Computer Access group'),
      StringStruct('FileDescription', 'JSON Builder'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'JSONBuilder'),
      StringStruct('LegalCopyright', 'GPL-3.0'),
      StringStruct('OriginalFilename', 'JSONBuilder.exe'),
      StringStruct('ProductName', 'JSON Builder'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")

a = Analysis([os.path.join(root, "app.py")], pathex=[root], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=["tkinter", "matplotlib", "numpy", "scipy", "PIL"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="JSONBuilder", console=False, upx=False,
          version=versionFile)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="JSONBuilder")

# docs and translations beside the exe (sys.executable's folder), not inside _internal
import shutil
dist = os.path.join(DISTPATH, "JSONBuilder")
for folder in ("locale",):
    target = os.path.join(dist, folder)
    if os.path.isdir(target):
        shutil.rmtree(target)
    if os.path.isdir(os.path.join(root, folder)):  # no translations yet: the build must not stop here
        shutil.copytree(os.path.join(root, folder), target, ignore=shutil.ignore_patterns("*.po"))
for name in ("README.md", "LICENSE"):
    if os.path.exists(os.path.join(root, name)):
        shutil.copy2(os.path.join(root, name), dist)
