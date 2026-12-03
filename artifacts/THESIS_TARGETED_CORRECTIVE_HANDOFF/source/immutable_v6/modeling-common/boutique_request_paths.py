"""Operation-stage approximations for Online Boutique v0.10.7.

Each group is a parallel fan-out followed by a join; groups are sequential.
One stage represents one CPU-consuming invocation, not an observed span.
See the v0.10.7 frontend handlers/rpc.go, checkoutservice/main.go, and
cartservice RedisCartStore.cs for the control flow. This is not the GAT graph.
"""
from __future__ import annotations

from control_oriented_simulator import SERVICES


def _recommendations(cart_items: int) -> list[tuple[str, ...]]:
    count = min(5, max(0, 9 - cart_items))
    return [("recommendationservice",), ("productcatalogservice",)] + [
        ("productcatalogservice",) for _ in range(count)
    ]


def _cart() -> list[tuple[str, ...]]:
    return [("cartservice",), ("redis-cart",)]


def _home(cart_items: int) -> list[tuple[str, ...]]:
    return ([("frontend",), ("currencyservice",), ("productcatalogservice",)]
            + _cart() + [("currencyservice",)] * 9 + [("adservice",)])


def _view_cart(cart_items: int) -> list[tuple[str, ...]]:
    return ([("frontend",), ("currencyservice",)] + _cart()
            + _recommendations(cart_items)
            + [("shippingservice",), ("currencyservice",)]
            + [stage for _ in range(cart_items)
               for stage in (("productcatalogservice",), ("currencyservice",))])


def operation_stages(operation: str, *, cart_items: int) -> tuple[tuple[str, ...], ...]:
    """Build stages for a successful top-level request including followed redirects.

    ``cart_items`` is the number of distinct products in the cart before the
    operation. For add, the caller must supply the number *after* the add.
    No request errors, retries, or network overhead are implied.
    """
    if type(cart_items) is not int or not 0 <= cart_items <= 9:
        raise ValueError("cart_items must be a distinct product count in [0, 9]")
    if operation == "browse":
        stages = _home(cart_items)
    elif operation == "product":
        stages = ([("frontend",), ("productcatalogservice",), ("currencyservice",)]
                  + _cart() + [("currencyservice",)] + _recommendations(1)
                  + [("adservice",)])
    elif operation == "view_cart":
        stages = _view_cart(cart_items)
    elif operation == "add":
        if cart_items < 1:
            raise ValueError("add requires the post-add distinct cart count")
        stages = ([("frontend",), ("productcatalogservice",), ("cartservice",),
                   ("redis-cart",), ("redis-cart",)] + _view_cart(cart_items))
    elif operation == "currency":
        stages = [("frontend",)] + _home(cart_items)
    elif operation == "checkout":
        if not cart_items:
            raise ValueError("driver substitutes add for an empty-cart checkout")
        stages = ([("frontend",), ("checkoutservice",)] + _cart()
                  + [stage for _ in range(cart_items)
                     for stage in (("productcatalogservice",), ("currencyservice",))]
                  + [("shippingservice",), ("currencyservice",), ("paymentservice",),
                     ("shippingservice",), ("cartservice",), ("redis-cart",),
                     ("emailservice",)]
                  + _recommendations(0) + [("currencyservice",)])
    else:
        raise ValueError(f"unsupported operation: {operation}")
    if any(service not in SERVICES for group in stages for service in group):
        raise RuntimeError("operation contains an unknown service")
    return tuple(stages)
