# Impact report walkthrough

Run the walkthrough from the repository root.

```sh
tmpdir=$(mktemp -d)
python -m atlas scan examples/impact_report/sample_app --out "$tmpdir/index"
python -m atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2
python -m atlas impact CheckoutService --root examples/impact_report/sample_app --depth 2 --format html --output "$tmpdir/impact.html"
python -m atlas impact rust_total --root examples/impact_report/sample_app --format json
```

The checkout report links the service to its endpoint, inherited implementation, pricing dependency, and test. The Rust query confirms that the indexer resolves symbols from `rust/src/lib.rs` as well.
