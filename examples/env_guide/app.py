from .settings import load_settings


def main() -> None:
    settings = load_settings()
    print(f"正在启动 {settings['service_name']}")


if __name__ == "__main__":
    main()
