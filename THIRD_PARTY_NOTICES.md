# Third-party notices / 第三方声明

ClearSweep uses the third-party runtime components listed below. Each component retains its respective license. The main branch's own code is licensed under [GPL-3.0-only](LICENSE).

| Component | Version | License / notice | Corresponding upstream source |
| --- | --- | --- | --- |
| Qt / Qt Quick, QML, Controls, Effects, SVG and Shader Tools | 6.12.0 | LGPL v3 and component-specific notices | [qtbase](https://github.com/qt/qtbase/archive/refs/tags/v6.12.0.tar.gz), [qtdeclarative](https://github.com/qt/qtdeclarative/archive/refs/tags/v6.12.0.tar.gz), [qtsvg](https://github.com/qt/qtsvg/archive/refs/tags/v6.12.0.tar.gz), [qtshadertools](https://github.com/qt/qtshadertools/archive/refs/tags/v6.12.0.tar.gz) |
| PySide6 / Shiboken6 | 6.12.0 | LGPL-3.0-only option stated in the distributed wheel metadata | [pyside-setup v6.12.0](https://github.com/pyside/pyside-setup/archive/refs/tags/v6.12.0.tar.gz) |
| CPython | 3.14.3 | Python Software Foundation license and included notices | https://www.python.org/downloads/release/python-3143/ |
| Tcl / Tk | 8.6.15 | Tcl/Tk permissive licenses | https://github.com/tcltk/tcl/tree/core-8-6-15 ; https://github.com/tcltk/tk/tree/core-8-6-15 |
| OpenSSL | 3.0.18 | Apache License 2.0 | https://github.com/openssl/openssl/tree/openssl-3.0.18 |
| PyInstaller bootloader | 6.22.3 | GPL v2 with the PyInstaller distribution exception | https://github.com/pyinstaller/pyinstaller/tree/v6.22.3 |

The Qt/PySide libraries are dynamically loaded from the one-file program's temporary extraction directory. ClearSweep does not restrict debugging or modification of LGPL-covered components as permitted by their licenses. No upstream runtime source modifications were made for this release. Build integration is implemented separately from upstream packages.

Full primary license texts are in `licenses/` and the downloadable `ThirdPartyNotices.txt`. Qt's component and bundled third-party notices are documented at https://doc.qt.io/qt-6/licenses-used-in-qt.html and the corresponding upstream module sources. Python's included license file contains additional bundled-runtime notices. Microsoft Windows and .NET Framework are system prerequisites and remain subject to their respective Microsoft licenses.

各版本的应用许可证以对应源码中的 `LICENSE` 为准，第三方组件继续适用各自的许可条款。
