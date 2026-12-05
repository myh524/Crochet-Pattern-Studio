"""One-click launcher for Crochet Pattern Studio with automatic free-port fallback."""
from __future__ import annotations

import socket
import sys

import uvicorn

from backend.app.config import settings


def _is_port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        if probe.connect_ex((host, port)) == 0:
            return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def _pick_port(host: str, preferred_port: int, max_tries: int = 20) -> int:
    for offset in range(max_tries):
        candidate = preferred_port + offset
        if _is_port_free(host, candidate):
            return candidate
    raise RuntimeError(f"无法找到可用端口（已尝试 {preferred_port}-{preferred_port + max_tries - 1}）")


def main() -> None:
    preferred_port = settings.port
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        preferred_port = int(sys.argv[1])

    port = _pick_port(settings.host, preferred_port)
    print("=" * 64)
    print("  Crochet Pattern Studio - 定制钩织图解智能打版工作台")
    print(f"  运行模式 (LLM_MODE): {settings.llm_mode}")
    if port != preferred_port:
        print(f"  [提示] 端口 {preferred_port} 已被占用，已自动切换至可用端口: {port}")
    print(f"  访问地址: http://{settings.host}:{port}")
    print("=" * 64)
    uvicorn.run(
        "backend.app.main:app",
        host=settings.host,
        port=port,
        reload=False,
    )


if __name__ == "__main__":
    main()
