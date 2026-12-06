#!/usr/bin/env python3
"""请求桌面端校验并交付生成的 PPTD（默认收编为 PPTX），等待实际交付路径。

用法：
    python3 request_delivery.py [--root 工作区根或子目录，默认 .] [--keep-pptd] <候选 .pptd 路径...>

退出码：0 = 全部候选均已交付；2 = 存在 skipped；1 = 通道/授权/协议错误或超时。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.dont_write_bytecode = True
from request_fold import exchange

OP = "slides_deck_delivery_v1"
CLIENT_ID = "pptx-delivery"
POLL_INTERVAL_S = 2.0


def main() -> int:
    parser = argparse.ArgumentParser(description="请求桌面端交付 PPTD")
    parser.add_argument("--root", default=".")
    parser.add_argument("candidates", nargs="+")
    parser.add_argument("--keep-pptd", action="store_true")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_intermixed_args()

    endpoint = os.environ.get("KIMI_WORK_CONTEXT_IPC", "").strip()
    if not endpoint:
        print("KIMI_WORK_CONTEXT_IPC 未设置：桌面端上下文通道不可用", file=sys.stderr)
        return 1
    root = os.path.abspath(args.root)
    payload = {
        "op": OP,
        "client_id": CLIENT_ID,
        "root": root,
        "candidates": [os.path.abspath(item) for item in args.candidates],
    }
    if args.keep_pptd:
        payload["keep_pptd"] = True
    deadline = time.monotonic() + args.timeout
    while True:
        try:
            resp = exchange(endpoint, payload)
        except Exception as err:
            print(f"交付请求失败（桌面端通道异常）: {err}", file=sys.stderr)
            return 1
        if "error" in resp:
            print(f"交付请求被拒: {resp.get('error')}: {resp.get('message')}", file=sys.stderr)
            if resp.get("error") == "access_denied":
                print(
                    "提示：access_denied 表示传入的 root 不在桌面端登记的任一会话工作区内"
                    f"（当前 root={root}）。请用 --root 指定工作区根的绝对路径重试；"
                    "若仍被拒，保留源 PPTD 交付并如实告知用户未完成 PPTX 转换。",
                    file=sys.stderr,
                )
            return 1
        status = resp.get("status")
        if status == "done":
            print(json.dumps(resp, ensure_ascii=False))
            skipped = resp.get("skipped") or []
            if skipped:
                print("以下文件未完成交付: " + json.dumps(skipped, ensure_ascii=False), file=sys.stderr)
                return 2
            return 0
        if status != "running":
            print(f"交付响应形态未知: {resp!r}", file=sys.stderr)
            return 1
        if time.monotonic() >= deadline:
            print("交付等待超时：桌面端仍未完成处理", file=sys.stderr)
            return 1
        time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    sys.exit(main())
