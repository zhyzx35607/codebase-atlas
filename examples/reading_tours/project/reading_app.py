"""用于演示源码阅读路线的迷你图书馆。"""


class Library:
    """保存书名，并提供简单的检索入口。"""

    def __init__(self, books: list[str]) -> None:
        self.books = books

    def find(self, keyword: str) -> list[str]:
        return [book for book in self.books if keyword.lower() in book.lower()]


def load_library(path: str) -> Library:
    """读取文本文件中的书名，并构造可查询的图书馆。"""
    with open(path, encoding="utf-8") as source:
        books = [line.strip() for line in source if line.strip()]
    return Library(books)


def main() -> None:
    """组装数据与查询，展示程序从入口到核心逻辑的调用顺序。"""
    library = load_library("books.txt")
    for title in library.find("python"):
        print(title)


if __name__ == "__main__":
    main()
