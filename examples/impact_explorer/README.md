# Impact explorer example

This synthetic app connects an HTTP endpoint to a service and two domain helpers:

```text
POST /checkout → checkout_endpoint → CheckoutService.checkout
                                      ├─ reserve_stock
                                      └─ calculate_total
```

Run the real indexing-to-impact smoke from the repository root. The impact
command builds an index from the current project source before rendering the
report:

```sh
python -m atlas impact examples/impact_explorer/sample_app --symbol CheckoutService --depth 2
```

The impact report should show the route handler as an incoming caller, the
service's inventory and pricing dependencies as outgoing callees, the
`POST /checkout` endpoint, and `tests/test_checkout.py` as a related test.
The example source uses FastAPI syntax for static route discovery; indexing it
does not execute the app or require FastAPI to be installed.
