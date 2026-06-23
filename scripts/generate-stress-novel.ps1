$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (!(Test-Path ".\.venv\Scripts\python.exe")) {
  Write-Host "Virtual env not found. Run .\scripts\install.ps1 first."
  exit 1
}

$script = @'
from pathlib import Path

out = Path("data/uploads/stress_novel_1m.txt")
out.parent.mkdir(parents=True, exist_ok=True)
paragraph = (
    "\u6797\u6f88\u6cbf\u7740\u65e7\u8857\u5411\u524d\uff0c\u96e8\u6c34\u843d\u5728\u94dc\u94b1\u8fb9\u7f18\uff0c"
    "\u661f\u56fe\u4eae\u8d77\u4e00\u679a\u5fae\u5f31\u7684\u5149\u70b9\u3002"
    "\u4ed6\u5fc5\u987b\u5728\u5de1\u591c\u53f8\u5c01\u8857\u4e4b\u524d\u627e\u5230\u7ebf\u7d22\uff0c"
    "\u5426\u5219\u8bb8\u665a\u7559\u4e0b\u7684\u63d0\u9192\u5c31\u4f1a\u53d8\u6210\u6700\u540e\u7684\u8b66\u544a\u3002"
    "\u8fd9\u4e00\u7ae0\u7ee7\u7eed\u63a8\u8fdb\u76ee\u6807\u3001\u963b\u788d\u3001"
    "\u4eba\u7269\u9009\u62e9\u548c\u7ae0\u672b\u60ac\u5ff5\u3002\n"
)
with out.open("w", encoding="utf-8") as handle:
    for chapter in range(1, 361):
        handle.write(f"\u7b2c{chapter}\u7ae0 \u661f\u56fe\u7b2c{chapter}\u6b21\u95ea\u70c1\n")
        for _ in range(72):
            handle.write(paragraph)
        handle.write("\n")
print(out)
'@

$script | & ".\.venv\Scripts\python.exe" -
