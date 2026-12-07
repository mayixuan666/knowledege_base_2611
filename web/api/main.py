"""
统一入口：合并"文件导入"与"智能问答"两个前端功能，只需启动这一个服务。
访问地址：http://127.0.0.1:8000/
"""
import sys
from pathlib import Path

# 直接用 `python web/api/main.py` 运行时，Python 只会把 web/api 目录加入 sys.path，
# 不会自动加入项目根目录，导致 `from web.api...` 这类绝对导入失败。
# 这里显式把项目根目录（main.py 往上数三级）加入 sys.path，保证无论从哪里启动都能正常导入。
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse

from web.api.import_service import import_router
from web.api.query_service import query_router


def _install_asyncio_exception_handler():
    """
    过滤 Windows 下的无害噪音日志。

    SSE 客户端收到 final 事件后会主动断开连接，Windows 的 ProactorEventLoop
    在回收 socket 时 shutdown 失败，会抛出：
        ConnectionResetError: [WinError 10054] 远程主机强迫关闭了一个现有的连接
    该异常发生在事件循环回调中，业务逻辑其实已正常结束，只需忽略。
    """
    loop = asyncio.get_running_loop()
    previous_handler = loop.get_exception_handler()

    def handler(loop, context):
        exc = context.get("exception")
        handle = context.get("handle")
        if isinstance(exc, ConnectionResetError) and handle is not None \
                and "_call_connection_lost" in repr(handle):
            return
        if previous_handler is not None:
            previous_handler(loop, context)
        else:
            loop.default_exception_handler(context)

    loop.set_exception_handler(handler)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _install_asyncio_exception_handler()
    yield


# 1. 创建唯一的应用
app = FastAPI(
    title="掌柜智库知识库",
    description="此文档是掌柜智库知识库（问答 + 导入）的API接口说明",
    lifespan=lifespan,
)

# 2. 跨域（只在这里配置一次）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 3. 挂载两个功能模块的路由
app.include_router(import_router)
app.include_router(query_router)


# 4. 统一前端入口页面
@app.get("/")
async def index():
    current_dir_parent_path = Path(__file__).absolute().parent.parent
    html_path = current_dir_parent_path / "page" / "index.html"
    return FileResponse(html_path)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
