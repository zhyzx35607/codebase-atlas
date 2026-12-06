"""展示查询参数、路径参数和 JSON 请求体的微型图书服务。"""

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Atlas 接口目录示例服务")
router = APIRouter(prefix="/api")


class BookCreate(BaseModel):
    title: str
    author: str
    price: float


_books: dict[int, dict[str, int | str | float]] = {
    1: {"id": 1, "title": "静态分析入门", "author": "林知行", "price": 38.5},
    2: {"id": 2, "title": "Python 服务实践", "author": "周明", "price": 52.0},
}


@router.get("/books")
async def list_books(q: str | None = None, limit: int = 10) -> list[dict[str, object]]:
    """按标题或作者搜索图书，最多返回 limit 条。"""
    matches = [
        book
        for book in _books.values()
        if q is None
        or q.casefold() in str(book["title"]).casefold()
        or q.casefold() in str(book["author"]).casefold()
    ]
    return matches[:limit]


@router.get("/books/{book_id}")
async def get_book(book_id: int) -> dict[str, int | str | float]:
    """按图书编号读取一条记录。"""
    book = _books.get(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="未找到该图书")
    return book


@router.post("/books", status_code=201)
async def create_book(payload: BookCreate) -> dict[str, int | str | float]:
    """用 JSON 请求体创建图书。"""
    book_id = max(_books, default=0) + 1
    book = {"id": book_id, **payload.dict()}
    _books[book_id] = book
    return book


app.include_router(router)
