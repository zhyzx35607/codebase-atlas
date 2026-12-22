from python_shop.reports.catalog import ReportCatalog


def render(catalog: ReportCatalog) -> str:
    return catalog.title
