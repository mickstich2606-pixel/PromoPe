from contract.block import make_context

from .block import BuildGraph, BuildGraphInput


def test_links_a_store_to_its_retailer_and_agreement() -> None:
    ctx = make_context()
    ctx.store.load_rows(
        "raw.stores",
        [
            {
                "store_id": "S001",
                "retailer_id": "R01",
                "region": "North",
                "cluster": "R01-NORTH-01",
            }
        ],
    )
    ctx.store.write(
        "clean.agreements",
        [
            {
                "agreement_id": "A001",
                "retailer_id": "R01",
                "stores": "S001",
                "products": "P001",
            }
        ],
    )
    out = BuildGraph().run(BuildGraphInput(), ctx).output
    kinds = {row["type"] for row in ctx.store.query("SELECT type FROM kpi.links")}
    assert out.links == 5
    assert kinds == {
        "belongs_to",
        "in_cluster",
        "signed_with",
        "covers_store",
        "covers_product",
    }
