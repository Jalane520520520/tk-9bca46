import re, sys
p = "app/spm_report/license.py"
s = open(p, encoding="utf-8").read()
s, n = re.subn(r'PUBLIC_KEY_B64 = ".*?"', 'PUBLIC_KEY_B64 = "%s"' % sys.argv[1], s)
open(p, "w", encoding="utf-8").write(s)
print("换了公钥", n, "处")
