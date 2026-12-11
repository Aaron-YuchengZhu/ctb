"""P1-1a: 幂等主键计算 + 原子状态读写 (契约 v1.8 §2.6 / DEVELOPMENT_CONSTRAINTS §4).

键 = SHA256(Input 内容) + SHA256(CTB 内容) + 期次 + 模块名。
禁文件名、禁 mtime、禁路径参与键；期次由调用方在算键前推导好 (§2.7 / ARCHITECTURE §3 step 0)。
仅做幂等机制，不含业务逻辑，不 import openpyxl / modules / interfaces。
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from core.models import RunRecord

_FILE_BYTES = 64 * 1024


def file_sha256(path: str | Path) -> str:
    """流式读文件全部字节，返回 SHA256 十六进制串。不读文件名/mtime/路径。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_FILE_BYTES):
            h.update(chunk)
    return h.hexdigest()


def make_key(input_sha: str, ctb_sha: str, period: str, module: str) -> str:
    """两个十六进制 SHA256 串 + 期次 + 模块名 → 幂等键 (SHA256 十六进制串)。

    契约 §2.6 签名：调用方先 file_sha256 得到 sha 串存入 RunRecord 再传进来，
    避免重复哈希。参数顺序固定为 (input_sha, ctb_sha, period, module)，
    各部分以长度前缀分隔，杜绝拼接歧义（如 a|bc 与 ab|c）。
    """
    h = hashlib.sha256()
    for part in (input_sha, ctb_sha, period, module):
        raw = part.encode("utf-8")
        h.update(len(raw).to_bytes(8, "big"))
        h.update(raw)
    return h.hexdigest()


def _record_to_dict(r: RunRecord) -> dict:
    return {
        "key": r.key,
        "run_id": r.run_id,
        "input_sha256": r.input_sha256,
        "ctb_sha256": r.ctb_sha256,
        "period": r.period,
        "module": r.module,
        "module_version": r.module_version,
        "status": r.status,
        "started_at": r.started_at,
        "finished_at": r.finished_at,
        "output_path": r.output_path,
        "report_dir": r.report_dir,
        "forced": r.forced,
        "force_reason": r.force_reason,
        "retry_of": r.retry_of,
        "period_source": r.period_source,
    }


def _record_from_dict(d: dict) -> RunRecord:
    return RunRecord(
        key=d["key"],
        run_id=d["run_id"],
        input_sha256=d["input_sha256"],
        ctb_sha256=d["ctb_sha256"],
        period=d["period"],
        module=d["module"],
        module_version=d["module_version"],
        status=d["status"],
        started_at=d["started_at"],
        finished_at=d["finished_at"],
        output_path=d["output_path"],
        report_dir=d["report_dir"],
        forced=d["forced"],
        force_reason=d["force_reason"],
        retry_of=d["retry_of"],
        period_source=d["period_source"],
    )


def _load_all(state_path: str | Path) -> list[dict]:
    p = Path(state_path)
    if not p.exists():
        return []
    with open(p, "r", encoding="utf-8") as f:
        text = f.read()
    if not text.strip():
        return []
    doc = json.loads(text)
    return list(doc.get("runs", []))


def lookup(state_path: str | Path, key: str) -> RunRecord | None:
    """返回该 key 最近一条记录（dict 顺序追加，取末尾），无则 None。

    返回值供编排层判定：status==SUCCESS → 命中成功，exit 2 零落盘；
    status in {PARTIAL, FAILED} → 可重跑，由编排层标 retry_of。
    """
    runs = _load_all(state_path)
    for item in reversed(runs):
        if item.get("key") == key:
            return _record_from_dict(item)
    return None


def record(state_path: str | Path, run_record: RunRecord) -> None:
    """追加一条记录并原子落盘：写 .tmp 到同目录 → fsync → os.replace。

    写失败（含 os.replace 抛错）只删除 .tmp，不改动目标文件，不留半成品；
    目标是完整旧文件或完整新文件，不存在半截 JSON。
    """
    p = Path(state_path)
    data = {"version": 1, "runs": _load_all(p) + [_record_to_dict(run_record)]}

    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
