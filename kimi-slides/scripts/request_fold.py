#!/usr/bin/env python3
"""request_fold.py — 请求桌面端把借出的 PPTD 工作副本折回同名 .pptx，并等待终态。

通道：桌面 main 进程的 app-context 本地服务（endpoint 在环境变量
KIMI_WORK_CONTEXT_IPC；macOS/Linux 是 0600 unix socket，Windows 是命名管道）。
折回走云端导出，超过 app-context 单次处理预算，op 为「提交即返 + 轮询取结果」两段式。

用法：
    python3 request_fold.py [工作区根或子目录，默认 .] [--timeout 180]

退出码：0 = conflicts、stuck、deferred 均为空（folded/synced 含目标才算目标完成）；
2 = 有 conflicts / stuck / deferred（折回未完成，原 PPTX 未覆盖，不得自动另存）；
1 = 通道/授权/协议错误（同样按未完成如实告知）。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time

OP = "flush_slides_decks"
CLIENT_ID = "pptx-fold"
POLL_INTERVAL_S = 2.0


def exchange(endpoint: str, payload: dict) -> dict:
    """发一行 JSON、收一行 JSON。每次调用都是新连接（服务端一问一答后即关闭）。"""
    line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    if os.name == "nt":
        with open(endpoint, "r+b", buffering=0) as pipe:
            pipe.write(line)
            return json.loads(_read_line(pipe))
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(10)
        sock.connect(endpoint)
        sock.sendall(line)
        return json.loads(_read_line(sock))
    finally:
        sock.close()


def _read_line(io_obj) -> str:
    buf = bytearray()
    while True:
        chunk = io_obj.read(1) if hasattr(io_obj, "read") else io_obj.recv(1)
        if not chunk:
            break
        if chunk == b"\n":
            break
        buf += chunk
        if len(buf) > 64 * 1024:
            raise RuntimeError("response too large")
    return buf.decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="请求桌面端折回借出的 PPTD 工作副本")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()

    endpoint = os.environ.get("KIMI_WORK_CONTEXT_IPC", "").strip()
    if not endpoint:
        print("KIMI_WORK_CONTEXT_IPC 未设置：桌面端上下文通道不可用", file=sys.stderr)
        return 1
    root = os.path.abspath(args.root)
    deadline = time.monotonic() + args.timeout

    while True:
        try:
            resp = exchange(endpoint, {"op": OP, "root": root, "client_id": CLIENT_ID})
        except Exception as err:
            print(f"折回请求失败（桌面端通道异常）: {err}", file=sys.stderr)
            return 1

        if "error" in resp:
            print(f"折回请求被拒: {resp.get('error')}: {resp.get('message')}", file=sys.stderr)
            if resp.get("error") == "access_denied":
                print(
                    "提示：access_denied 表示传入的 root 不在桌面端登记的任一会话工作区内"
                    f"（当前 root={root}）。请把工作区根的绝对路径作为第一个参数重试；"
                    "若仍被拒，如实告知用户折回未执行即可。",
                    file=sys.stderr,
                )
            return 1
        status = resp.get("status")
        if status == "done":
            print(json.dumps(resp, ensure_ascii=False))
            conflicts = resp.get("conflicts") or []
            stuck = resp.get("stuck") or []
            deferred = resp.get("deferred") or []
            if conflicts:
                print(
                    "conflict：工作副本与原 PPTX 两边都有修改，原 PPTX 未覆盖；请按当轮 "
                    "<pptx-routing-hint> 与 pptx-surgical 的 recover.py 只处理当前明确文件: "
                    + ", ".join(conflicts),
                    file=sys.stderr,
                )
            if stuck:
                print(
                    "stuck：有改动暂未回写原 PPTX（文件被占用/导出失败），修改仍保存在工作副本中，"
                    "桌面端会在后续触发点自动重试: " + ", ".join(stuck),
                    file=sys.stderr,
                )
            if deferred:
                print(
                    "deferred：导出正在退避或等待在途任务，暂未回写原 PPTX，修改仍保存在工作副本中，"
                    "桌面端会自动重试: " + ", ".join(deferred),
                    file=sys.stderr,
                )
            return 2 if conflicts or stuck or deferred else 0
        if status != "running":
            print(f"折回响应形态未知: {resp!r}", file=sys.stderr)
            return 1
        if time.monotonic() >= deadline:
            print("折回等待超时：桌面端仍未完成导出", file=sys.stderr)
            return 1
        time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    sys.exit(main())
