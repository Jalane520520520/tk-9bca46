"""SortableJS 1.15.6（MIT，github.com/SortableJS/Sortable），常用报告拖动排序用。
原样放在这里：打包只收 .py（--collect-submodules），不收 .js 文件。"""

from spm_report import sortable_js_1, sortable_js_2, sortable_js_3

SORTABLE_JS = "".join(
    (
        sortable_js_1.PART,
        sortable_js_2.PART,
        sortable_js_3.PART,
    )
)
