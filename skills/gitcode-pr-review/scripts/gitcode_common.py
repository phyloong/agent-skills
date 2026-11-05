#!/usr/bin/env python3
"""GitCode 脚本共用：API 地址、超时、令牌来源、PR 链接解析。

令牌只以「环境变量名」在脚本间传递；值在进程内读取，不进命令行、不进日志。
"""

import os
import re
from typing import Optional, Tuple

# GitCode API 基础 URL 与单次请求超时（秒）
BASE_URL = "https://api.gitcode.com/api/v5"
TIMEOUT = 30

# token 来源：本技能与 gitcode CLI 共用 GITCODE_TOKEN，GC_TOKEN 是 CLI 别名，
# GITCODE_ACCESS_TOKEN 是本技能旧版名字。
TOKEN_ENV_VARS = ("GITCODE_TOKEN", "GC_TOKEN", "GITCODE_ACCESS_TOKEN")

# GitCode PR 页面地址：/merge_requests/<n>（现网形态）或 /pulls/<n>。
PR_URL_PATTERN = re.compile(
    r"^(?:https?://)?(?:www\.)?gitcode\.com/"
    r"(?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?"
    r"/(?:merge_requests|pulls|pull)/(?P<number>\d+)(?:[/?#].*)?$",
    re.IGNORECASE,
)


def resolve_token(env_name: Optional[str] = None) -> Optional[str]:
    """按环境变量名取令牌；不传则按默认名单探测。都没设置时返回 None。

    传了 env_name 就只认那一个变量：调用方已用 probe_token.py 确认过它可用，
    脚本不再自作主张换别的名字。
    """
    if env_name:
        return os.environ.get(env_name)
    for name in TOKEN_ENV_VARS:
        value = os.environ.get(name)
        if value:
            return value
    return None


def auth_headers(token: Optional[str]):
    """令牌走 Authorization 头；调用方不要把它拼进 URL。"""
    return {"Authorization": f"Bearer {token}"} if token else None


# 找不到可用令牌时的统一提示；多处复用同一句，避免各写一版
TOKEN_HINT = "先用 probe_token.py 确认某个环境变量的令牌可用，再用 --token-env 指定它"


def api_request(method: str, url: str, token: Optional[str] = None, **kwargs):
    """发一次 GitCode 请求：令牌走 Authorization 头，401/403 再回退 access_token query。

    读、写、探测三条路径共用这段升级逻辑，避免各自实现出不同行为。
    抛出的异常信息不包含 URL，否则回退请求会把 access_token 带进日志。
    """
    import requests

    params = kwargs.pop("params", None)
    headers = dict(kwargs.pop("headers", None) or {})
    headers.update(auth_headers(token) or {})

    def send(use_query: bool):
        # 回退请求要在调用方原有 params 上追加，不能整体替换
        query = dict(params or {})
        if use_query:
            query["access_token"] = token
        try:
            return requests.request(method, url, headers=headers, timeout=TIMEOUT,
                                    params=(query or None), **kwargs)
        except requests.exceptions.RequestException as e:
            # 只清洗消息，保留异常类型（Timeout 仍可被上层按类型捕获）
            raise e.__class__(f"{type(e).__name__}: 请求失败") from None

    response = send(use_query=False)
    if token and response.status_code in (401, 403):
        response = send(use_query=True)
    return response


def parse_pr_url(url: str) -> Tuple[str, str, int]:
    """把 PR 链接拆成 (owner, repo, number)。

    页面上是 https://gitcode.com/<owner>/<repo>/merge_requests/<n>，
    接口路径是 /pulls/<n>，两种都收；.git、查询串、锚点会自动丢掉。
    """
    match = PR_URL_PATTERN.match(url.strip())
    if not match:
        raise ValueError(
            f"无法识别的 PR 链接: {url}\n"
            "期望形态: https://gitcode.com/<owner>/<repo>/merge_requests/<编号>"
        )
    return match.group("owner"), match.group("repo"), int(match.group("number"))

