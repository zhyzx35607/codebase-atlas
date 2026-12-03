"""Run the example checkout."""

from .checkout import checkout


def main() -> None:
    print(checkout("atlas-book", 2))


if __name__ == "__main__":
    main()
