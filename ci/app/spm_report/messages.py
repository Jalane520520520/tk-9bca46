"""The message catalog: every message the Client reads, in one place.

Page text, errors, dialogs and Report labels live here and nowhere else in
spm_report, so every wording change comes to Jalane for review (CODEOWNERS)
against "every message the client reads is professional" (CODING_STANDARDS.md).
The client-text-outside-catalog rule in semgrep-mechanical.yml fails a commit
that adds client text to any other module.

A message with a value to fill in is a str.format template with named fields.
"""

# A request the app will not answer as asked.
NOT_SIGNED_IN = "请先登录"
NO_SUCH_PAGE = "没有这个页面"
NO_SUCH_FILE = "找不到文件"
NO_SUCH_PICTURE = "没有这张图"
FORM_UNREADABLE = "提交的内容无法识别，请刷新页面后重试。"
FORM_TOO_BIG = "提交的内容太大，请刷新页面后重试。"
PICTURE_TOO_BIG = "图片超过 {megabytes} MB，请压缩后重试"
CLOSING = "程序正在关闭，请稍候再打开。"
DATABASE_UNREACHABLE = "无法连接到数据库：{reason}"

# The way back to the main page, ending a refusal or a fault.
BACK = "返回"
BACK_LINK = f"<a href=/>{BACK}</a>"

# An Operator asking for an Admin page.
NO_PICTURE_RIGHT = f"仅管理员可更换测点图。{BACK_LINK}"
NO_DB_RIGHT = f"仅管理员可修改数据库连接。{BACK_LINK}"
NO_ACCOUNT_RIGHT = f"仅管理员可管理账号。{BACK_LINK}"

# A fault in the app while it answered (web_handler.py).
FAULT_HEADING = "程序错误"
FAULT = (
    "程序发生错误，本次操作未完成。请重试；如问题仍然存在，"
    "请将本机的 desktop.log 文件发送给供应商。"
)
FAULT_NUMBER = "（错误编号：{number}）"
