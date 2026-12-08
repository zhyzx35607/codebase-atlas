"""Run the example checkout flow from the command line."""

from sample_store.api import checkout_route


def main() -> None:
    print(checkout_route(1_000, 10))


if __name__ == "__main__":
    main()
