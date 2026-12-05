"""A worker that depends on the checkout factory."""

from .checkout_factory import create_checkout


def process_checkout():
    return create_checkout()
