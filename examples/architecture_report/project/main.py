"""本地启动入口。"""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("atlas_shop.app:app", host="127.0.0.1", port=8000)
