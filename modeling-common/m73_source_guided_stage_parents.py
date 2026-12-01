"""Opt-in source-guided parent labels for the *approximate* v0.10.7 stage model.

These labels describe the intended caller of a modeled CPU stage, NOT a
verified runtime RPC/span, its exact count, its timing, or its duration.
The generator refuses unknown operations and mismatches with operation_stages.
It MUST NEVER be used to certify Jaeger-equivalent 10+3 inputs or PPO 105D.

Pinned upstream evidence (source code, not trace evidence):
https://github.com/GoogleCloudPlatform/microservices-demo/blob/v0.10.7/src/frontend/rpc.go
https://github.com/GoogleCloudPlatform/microservices-demo/blob/v0.10.7/src/frontend/handlers.go
https://github.com/GoogleCloudPlatform/microservices-demo/blob/v0.10.7/src/checkoutservice/main.go
https://github.com/GoogleCloudPlatform/microservices-demo/blob/v0.10.7/src/recommendationservice/recommendation_server.py
https://github.com/GoogleCloudPlatform/microservices-demo/blob/v0.10.7/src/cartservice/src/cartstore/RedisCartStore.cs
"""
from __future__ import annotations

from boutique_request_paths import operation_stages
from control_oriented_simulator import SERVICE_EDGES

PROVENANCE = "SOURCE_GUIDED_V0.10.7_MODELED_STAGES_NOT_RUNTIME_TRACES"


def source_guided_stage_parents(operation: str, cart_items: int,
                                groups: tuple[tuple[str, ...], ...]):
    """Return (parents_by_group, provenance) to attach as diagnostic metadata.

    Every call is explicitly identified by operation *and its position in the
    control-flow approximation*. Structural alignment is mandatory. `None`
    denotes a frontend HTTP entry (or another unknown caller), not a zero RPC.
    """
    planned: list[tuple[str, str | None]] = []

    def emit(service: str, caller: str | None) -> None:
        if caller is not None and (caller, service) not in SERVICE_EDGES:
            raise ValueError(f"Unsupported source-guided edge {caller}->{service}")
        planned.append((service, caller))

    def cart(caller: str) -> None:
        emit('cartservice', caller)
        emit('redis-cart', 'cartservice')

    def recommendations(cart_count: int) -> None:
        # RecommendationService.ListRecommendations -> ProductCatalog.ListProducts;
        # frontend separately looks up returned product IDs. The stage model's
        # count is approximate and may differ from actual dynamic branching.
        emit('recommendationservice', 'frontend')
        emit('productcatalogservice', 'recommendationservice')
        for _ in range(min(5, max(0, 9 - cart_count))):
            emit('productcatalogservice', 'frontend')

    def view_cart_tail(cart_count: int) -> None:
        emit('currencyservice', 'frontend')
        cart('frontend')
        recommendations(cart_count)
        emit('shippingservice', 'frontend')
        emit('currencyservice', 'frontend')
        for _ in range(cart_count):
            emit('productcatalogservice', 'frontend')
            emit('currencyservice', 'frontend')

    def home(cart_count: int) -> None:
        emit('frontend', None)
        emit('currencyservice', 'frontend')
        emit('productcatalogservice', 'frontend')
        cart('frontend')
        for _ in range(9):
            emit('currencyservice', 'frontend')
        emit('adservice', 'frontend')

    # Generate provenance-aware labels independently from the stage builder,
    # and refuse even a single diverging (service, ordinal) stage.
    if operation == 'browse':
        home(cart_items)
    elif operation == 'product':
        emit('frontend', None)
        emit('productcatalogservice', 'frontend')
        emit('currencyservice', 'frontend')
        cart('frontend')
        emit('currencyservice', 'frontend')
        recommendations(1)
        emit('adservice', 'frontend')
    elif operation == 'view_cart':
        emit('frontend', None)
        view_cart_tail(cart_items)
    elif operation == 'add':
        emit('frontend', None)
        emit('productcatalogservice', 'frontend')
        emit('cartservice', 'frontend')
        emit('redis-cart', 'cartservice')
        emit('redis-cart', 'cartservice')
        emit('frontend', None)  # frontend follows add-to-cart redirect
        view_cart_tail(cart_items)
    elif operation == 'currency':
        emit('frontend', None)
        home(cart_items)
    elif operation == 'checkout':
        emit('frontend', None)
        emit('checkoutservice', 'frontend')
        cart('checkoutservice')
        for _ in range(cart_items):
            emit('productcatalogservice', 'checkoutservice')
            emit('currencyservice', 'checkoutservice')
        for service in ('shippingservice', 'currencyservice', 'paymentservice',
                        'shippingservice', 'cartservice'):
            emit(service, 'checkoutservice')
        emit('redis-cart', 'cartservice')
        emit('emailservice', 'checkoutservice')
        recommendations(0)
        emit('currencyservice', 'frontend')
    else:
        raise ValueError(f"Unsupported operation: {operation}")

    expected = operation_stages(operation, cart_items=cart_items)
    actual_groups = tuple(tuple(g) for g in groups)
    generated = tuple((service,) for service, _ in planned)
    if generated != expected or actual_groups != expected:
        raise ValueError("SOURCE/STAGE DRIFT: cannot attribute changed operation stages")
    return tuple((caller,) for _, caller in planned), PROVENANCE
