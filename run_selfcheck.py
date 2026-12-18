"""SPM自检.exe 入口。客户双击：报告写桌面并打开。测试用：SPM自检.exe --out <文件夹>（不打开）。"""

import sys
from pathlib import Path

from spm_report.selfcheck import main

if __name__ == "__main__":
    out = (
        Path(sys.argv[2])
        if len(sys.argv) > 2 and sys.argv[1] == "--out"
        else None
    )
    main(out_dir=out, open_file=out is None)
