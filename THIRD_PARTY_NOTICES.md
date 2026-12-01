# Third-party software

The MIT license covers MotionPing's own source only. The Windows installer bundles separately licensed runtime libraries. Their available wheel notices and exact installed versions are included in `third_party_licenses/` inside the installation. Review these licenses before redistributing.

- Python: https://www.python.org/downloads/source/ and https://docs.python.org/3/license.html
- Qt / PySide6 (LGPLv3/GPLv3/commercial, depending on component): https://www.qt.io/licensing/open-source-lgpl-obligations and https://download.qt.io/official_releases/QtForPython/ ; Qt source: https://download.qt.io/official_releases/qt/
- OpenCV: https://github.com/opencv/opencv ; opencv-python wheels: https://github.com/opencv/opencv-python
- NumPy: https://github.com/numpy/numpy
- PyAV: https://github.com/PyAV-Org/PyAV ; bundled FFmpeg libraries: https://ffmpeg.org/download.html and https://ffmpeg.org/legal.html
- PyWinRT: https://github.com/pywinrt/pywinrt
- PyInstaller: https://github.com/pyinstaller/pyinstaller

The executable uses a one-directory bundle so dynamically linked Qt libraries are accessible as separate files. Users may replace compatible LGPL libraries and reverse engineer for debugging modifications to such libraries as permitted by their licenses. The optional YOLOX model is downloaded separately when smart detection is enabled; see https://huggingface.co/opencv/opencv_zoo for its applicable notices.

The maintainer must verify the exact bundled components and provide any corresponding source or other redistribution materials required by their licenses before publicly distributing binaries. These links and wheel notices are not a certification of license compliance.
