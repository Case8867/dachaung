"""仓库卫生检查：本地运行产物与密钥是否被误提交（M7 阶段一使用）。

检查三类问题：
1. 被 git 跟踪的产物：数据库、pyc、缓存、上传文件、node_modules、dist、.env；
2. 被跟踪文件里的密钥特征：私钥块、超长疑似密钥赋值；
3. 单文件超过 1 MiB 的跟踪文件。

用法：
    python tools/check-repo-hygiene.py
退出码 1 表示发现需要清理的项。
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ARTIFACT_PATTERNS = (
    re.compile(r"(^|/)app\.db$"),
    re.compile(r"\.pyc$"),
    re.compile(r"(^|/)__pycache__/"),
    re.compile(r"\.pytest_cache/"),
    re.compile(r"(^|/)data/records/"),
    re.compile(r"(^|/)node_modules/"),
    re.compile(r"(^|/)dist/"),
    re.compile(r"(^|/)\.env$"),
    re.compile(r"(^|/)\.pytest-records/"),
)

SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "私钥块"),
    (re.compile(r"(?i)(api_?v3_?key|app_?secret|session_?signing_?secret|phone_?lookup_?secret)\s*=\s*['\"]?[A-Za-z0-9+/=]{20,}"), "疑似真实密钥"),
    (re.compile(r"(?i)(mch_?id|merchant_?id)\s*=\s*['\"]?\d{8,}"), "疑似真实商户号"),
)

MAX_BYTES = 1024 * 1024
TEXT_SUFFIXES = {".py", ".js", ".ts", ".json", ".yaml", ".yml", ".md", ".env", ".example", ".toml", ".ini", ".txt", ".ps1", ".css", ".vue", ".wxml"}


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SystemExit("当前目录不是 git 仓库，无法检查跟踪文件")
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main() -> int:
    files = tracked_files()
    problems: list[str] = []

    for name in files:
        for pattern in ARTIFACT_PATTERNS:
            if pattern.search(name):
                problems.append(f"跟踪了运行产物：{name}")
                break

    for name in files:
        path = ROOT / name
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > MAX_BYTES:
            problems.append(f"跟踪文件超过 1 MiB：{name}（{size // 1024} KiB）")
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in (".env.example", ".gitignore"):
            continue
        if size > 512 * 1024:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "change-me" in text:
            # 模板文件里的占位符不算泄露，但要避免占位符出现在真实配置文件
            if name.endswith(".env.example") or name.endswith(".env.template"):
                continue
        if name.endswith(".env.example") or name.endswith(".env.template"):
            continue
        for pattern, label in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                problems.append(f"{name}:{line}: {label}：{match.group(0)[:40]}")

    print(f"检查跟踪文件：{len(files)} 个")
    if problems:
        print("\n发现：")
        for item in problems:
            print("  -", item)
        print(f"\n结论：{len(problems)} 项需要处理。")
        return 1
    print("结论：未发现被跟踪的运行产物或明显密钥。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
