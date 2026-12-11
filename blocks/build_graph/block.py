"""build_graph: retailer, store, cluster, product, and agreement links."""

from __future__ import annotations

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings


class BuildGraphInput(BaseModel):
    """No inputs: the clean agreement table and the raw master data are enough."""


class BuildGraphOutput(BaseModel):
    links: int
    graph_nodes: int
    summary: str


class BuildGraph(Block[BuildGraphInput, BuildGraphOutput]):
    name = "build_graph"
    input_model = BuildGraphInput
    output_model = BuildGraphOutput
    settings_model = NoSettings

    def run(
        self, inputs: BuildGraphInput, ctx: BlockContext
    ) -> BlockResult[BuildGraphOutput]:
        links: list[dict[str, str]] = []
        stores_table = (
            "clean.stores" if "clean.stores" in ctx.store.tables() else "raw.stores"
        )
        for store in ctx.store.query(
            f"SELECT store_id, retailer_id, cluster FROM {stores_table}"
        ):
            links.append(
                {
                    "source": str(store["store_id"]),
                    "target": str(store["retailer_id"]),
                    "type": "belongs_to",
                }
            )
            links.append(
                {
                    "source": str(store["store_id"]),
                    "target": str(store["cluster"]),
                    "type": "in_cluster",
                }
            )
        for agreement in ctx.store.query(
            "SELECT agreement_id, retailer_id, stores, products FROM clean.agreements"
        ):
            agreement_id = str(agreement["agreement_id"])
            links.append(
                {
                    "source": agreement_id,
                    "target": str(agreement["retailer_id"]),
                    "type": "signed_with",
                }
            )
            for store_id in str(agreement["stores"] or "").split("|"):
                if store_id:
                    links.append(
                        {
                            "source": agreement_id,
                            "target": store_id,
                            "type": "covers_store",
                        }
                    )
            products = agreement.get("products")
            for product_id in str(products or "").split("|"):
                if product_id:
                    links.append(
                        {
                            "source": agreement_id,
                            "target": product_id,
                            "type": "covers_product",
                        }
                    )
        ctx.store.write("kpi.links", links)
        nodes = len(ctx.graph) if ctx.graph is not None else 0
        ctx.note(f"{len(links)} links; graph file has {nodes} nodes")
        return ctx.result(
            BuildGraphOutput(
                links=len(links),
                graph_nodes=nodes,
                summary=f"{len(links)} links between retailers, stores, and agreements",
            )
        )
