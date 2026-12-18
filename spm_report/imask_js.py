"""IMask 7.6.1（MIT，github.com/uNmAnNeR/imaskjs；npm 包 sha512-sJlIFM7e…K2dg== 下载后自己算过，对上），
时间段的 24 小时时间框用：就在框里打字、改，不弹窗（用户 11-26）。原样放在这里：打包只收 .py（--collect-submodules）。
调用照官方 guide「IMask(element, maskOptions)」（浏览器里全局 IMask 就是这个函数，没有 IMask.default）；
配置照 github.com/uNmAnNeR/imaskjs/issues/53 里 kl3sk 2020-01-13 的 HH:MM 写法原样用。"""

from spm_report import imask_js_1, imask_js_2, imask_js_3, imask_js_4

IMASK_JS = "".join(
    (
        imask_js_1.PART,
        imask_js_2.PART,
        imask_js_3.PART,
        imask_js_4.PART,
    )
)
