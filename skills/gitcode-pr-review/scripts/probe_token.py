#!/usr/bin/env python3
"""探测一个环境变量里的 GitCode 令牌是否可用。

只接收一个环境变量名。令牌的值只在脚本内部读取，任何情况下都不打印、不写文件。
判断方式是一次 GET /user：GitCode 对匿名请求返回 401，对有效令牌返回 200。
令牌走 Authorization 头，401/403 时再由共用逻辑回退 access_token query，
与读写脚本用同一条升级路径，避免"探测通过、实际调用被拒"。

用法:
    python3 probe_token.py GITCODE_TOKEN

退出码:
    0  可用
    1  不可用（两种通道都被 401/403 拒绝）
    2  变量未设置 / 用法错误 / 缺少依赖
    3  网络问题或非鉴权错误（无法判定，不代表令牌无效）
"""

import os
import sys

from gitcode_common import BASE_URL, api_request


def probe(name: str) -> int:
    token = os.environ.get(name)
    if not token:
        print(f"{name}: 未设置")
        return 2

    try:
        import requests
    except ImportError:
        print("缺少 requests 库：pip install requests")
        return 2

    try:
        resp = api_request("GET", f"{BASE_URL}/user", token)
    except requests.exceptions.RequestException as e:
        print(f"{name}: 探测失败（网络错误 {type(e).__name__}），无法判断令牌是否有效")
        return 3

    if resp.status_code == 200:
        try:
            data = resp.json()
        except ValueError:
            data = {}
        who = data.get("login") or data.get("name") or "unknown"
        print(f"{name}: 可用（用户 {who}）")
        return 0

    if resp.status_code in (401, 403):
        print(f"{name}: 不可用（HTTP {resp.status_code}）")
        return 1

    # 429/5xx 这类不是令牌的问题，别让调用方误以为要换令牌
    print(f"{name}: 无法判定（HTTP {resp.status_code}，非鉴权错误），稍后重试")
    return 3


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python3 probe_token.py <环境变量名>")
        return 2
    return probe(sys.argv[1])


if __name__ == "__main__":
    sys.exit(main())
