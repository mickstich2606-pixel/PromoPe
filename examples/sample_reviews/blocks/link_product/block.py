"""link_product: attach product name, category and supplier to each review. Ready-made."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult


class TaggedReview(BaseModel):
    review_id: str
    product_id: str
    created_at: date
    rating: int
    text: str
    theme: str


class LinkProductInput(BaseModel):
    reviews: list[TaggedReview]


class LinkedReview(TaggedReview):
    product_name: str
    category: str
    supplier_id: str
    supplier_name: str


class LinkProductOutput(BaseModel):
    reviews: list[LinkedReview]
    unlinked: list[str]


class LinkProduct(Block[LinkProductInput, LinkProductOutput]):
    name = "link_product"
    input_model = LinkProductInput
    output_model = LinkProductOutput

    def run(
        self, inputs: LinkProductInput, ctx: BlockContext
    ) -> BlockResult[LinkProductOutput]:
        rows = ctx.store.query(
            "SELECT p.product_id, p.name AS product_name, p.category, p.supplier_id, "
            "s.name AS supplier_name "
            "FROM raw.products p LEFT JOIN raw.suppliers s USING (supplier_id)"
        )
        products = {row["product_id"]: row for row in rows}
        linked, unlinked = [], []
        for review in inputs.reviews:
            product = products.get(review.product_id)
            if product is None:
                unlinked.append(review.review_id)
                continue
            linked.append(
                LinkedReview(
                    **review.model_dump(),
                    product_name=product["product_name"],
                    category=product["category"],
                    supplier_id=product["supplier_id"],
                    supplier_name=product["supplier_name"] or "",
                )
            )
        if unlinked:
            ctx.decide(
                "unlinked reviews",
                f"dropped {len(unlinked)}",
                "their product_id is not in raw.products",
            )
        ctx.note(f"linked {len(linked)} reviews to {len(products)} products")
        return ctx.result(LinkProductOutput(reviews=linked, unlinked=unlinked))
