"""Generate the sample's synthetic data: products, suppliers, reviews, answer key.

    python examples/sample_reviews/data/generate.py --seed 42 --out examples/sample_reviews/data/out

What is planted (and written to _key/answer_key.json, which systems never read):
  - two faulty products from one supplier: defect and safety complaints rise
    in weeks 3 and 4
  - decoy: a delivery-complaint spike on one product (a courier problem, not a
    product problem): the rate test should flag it, the evidence check drop it
  - decoy: a product with steady, high price complaints: should not be flagged
Some review texts are written so a keyword tagger gets them wrong (negations,
no keyword at all). A model should do better there.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

STATEMENT = 0  # the sample is not one of the event's problem statements
START = date(2026, 11, 2)  # a Monday
WEEKS = 4
N_PRODUCTS = 60
N_REVIEWS_TARGET = 1500

THEMES = ["defect", "safety", "delivery", "packaging", "price", "service", "praise"]

CATEGORIES = {
    "kitchen": [
        "Kettle",
        "Toaster",
        "Blender",
        "Rice Cooker",
        "Hand Mixer",
        "Air Fryer",
    ],
    "heating": ["Fan Heater", "Oil Radiator", "Heated Blanket", "Desk Heater"],
    "audio": ["Headphones", "Speaker", "Soundbar", "Earbuds"],
    "home": ["Lamp", "Vacuum", "Humidifier", "Iron"],
    "outdoor": ["Torch", "Camping Stove", "Cooler", "Garden Light"],
    "toys": ["Robot Kit", "Puzzle", "Drone", "Ride-on Car"],
    "beauty": ["Hair Dryer", "Straightener", "Shaver", "Toothbrush"],
    "office": ["Desk Lamp", "Shredder", "Label Printer", "Monitor Stand"],
}
SUPPLIERS = [
    "Northwind Goods",
    "Apex Assembly",
    "Harbor Trading",
    "Keystone Works",
    "Lumen Partners",
    "Meridian Supply",
    "Brightline Components",
    "Cedar Industrial",
    "Orbit Manufacturing",
    "Pioneer Source",
    "Quarry Lane",
    "Summit Electric",
]

FAULTY = ["P010", "P033"]
FAULTY_SUPPLIER = "S07"
DECOY_DELIVERY = "P025"
DECOY_STEADY_PRICE = "P051"

TEMPLATES = {
    "defect": [
        "The {name} broke after a week.",
        "Stopped working after three days, very disappointed.",
        "Faulty unit, the switch is loose.",
        "The {name} cracked along the seam the first time I used it.",
        "Leaks from the bottom every time.",
        "It just died after two days of normal use.",
        "Dead on day four. Not impressed.",
    ],
    "safety": [
        "The {name} overheats and the handle gets too hot to touch.",
        "Smelled like burning plastic after ten minutes.",
        "Sparks came out of the plug when I switched it on.",
        "It gave me a jolt when I touched the metal side.",
        "Way too hot, I am worried it could start a fire.",
    ],
    "delivery": [
        "Arrived a week late.",
        "The courier left it at the wrong address.",
        "Delivery took forever and tracking never updated.",
        "Still waiting, the parcel never came.",
        "Shipping was slow, the {name} itself is fine.",
    ],
    "packaging": [
        "The box was crushed when it arrived.",
        "Packaging was torn and a part was missing.",
        "Came in a dented box, the {name} is scratched.",
        "Poorly wrapped, the {name} rattled around inside.",
    ],
    "price": [
        "Overpriced for what you get.",
        "Too expensive compared to similar ones.",
        "Not worth the money.",
        "Cheaper versions do the same job.",
    ],
    "service": [
        "Customer service never replied to my emails.",
        "Asked for a refund twice, nobody answered.",
        "Support was rude and unhelpful.",
        "Tried to return it and the agent hung up on me.",
    ],
    "praise": [
        "Love this {name}, works well.",
        "Excellent build quality.",
        "Does exactly what it says.",
        "Really happy with it.",
        "Perfect for our kitchen table, would recommend.",
        "Solid and quiet, five stars.",
    ],
}
# Praise a keyword tagger gets wrong (a negation, a price word). Used for a few
# percent of praise reviews, so the keyword baseline is imperfect but usable.
PRAISE_TRAPS = ["No defects at all, very happy.", "Great value, would recommend."]
PRAISE_TRAP_RATE = 0.06
RATING = {
    "defect": (1, 2),
    "safety": (1, 1),
    "delivery": (2, 3),
    "packaging": (2, 3),
    "price": (2, 3),
    "service": (1, 2),
    "praise": (4, 5),
}
NORMAL_MIX = {
    "praise": 0.80,
    "defect": 0.04,
    "delivery": 0.05,
    "packaging": 0.04,
    "price": 0.04,
    "service": 0.025,
    "safety": 0.005,
}


def theme_mix(product_id: str, week: int) -> dict[str, float]:
    """The theme probabilities for one product in one week."""
    if product_id in FAULTY and week >= 2:
        bad = 0.45 if week == 2 else 0.65
        return {
            "defect": bad * 0.65,
            "safety": bad * 0.35,
            "praise": (1 - bad) * 0.85,
            "delivery": (1 - bad) * 0.15,
        }
    if product_id == DECOY_DELIVERY and week >= 2:
        return {"delivery": 0.5, "praise": 0.47, "defect": 0.03}
    if product_id == DECOY_STEADY_PRICE:
        return {"price": 0.35, "praise": 0.6, "defect": 0.05}
    return NORMAL_MIX


def pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def build(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    suppliers = [
        {"supplier_id": f"S{i + 1:02d}", "name": name}
        for i, name in enumerate(SUPPLIERS)
    ]
    cats = list(CATEGORIES)
    products = []
    for i in range(N_PRODUCTS):
        pid = f"P{i + 1:03d}"
        category = cats[i % len(cats)]
        item = CATEGORIES[category][(i // len(cats)) % len(CATEGORIES[category])]
        supplier = FAULTY_SUPPLIER if pid in FAULTY else f"S{rng.randint(1, 12):02d}"
        if pid not in FAULTY and supplier == FAULTY_SUPPLIER:
            supplier = "S08"  # keep the faulty supplier's pair easy to see
        products.append(
            {
                "product_id": pid,
                "name": f"{item} {chr(65 + i % 26)}{i // 26 + 1}",
                "category": category,
                "supplier_id": supplier,
            }
        )
    # The planted products get more reviews, so the weekly test has enough data.
    busy = {*FAULTY, DECOY_DELIVERY, DECOY_STEADY_PRICE}
    weight = {
        p["product_id"]: 5.0 if p["product_id"] in busy else rng.uniform(0.6, 1.4)
        for p in products
    }
    per_unit = N_REVIEWS_TARGET / sum(weight.values()) / WEEKS
    names = {p["product_id"]: p["name"] for p in products}

    reviews: list[dict[str, Any]] = []
    themes: dict[str, str] = {}
    for week in range(WEEKS):
        for pid in names:
            expected = weight[pid] * per_unit
            count = max(0, round(rng.gauss(expected, expected**0.5)))
            for _ in range(count):
                theme = pick(rng, theme_mix(pid, week))
                rid = f"R{len(reviews) + 1:05d}"
                if theme == "praise" and rng.random() < PRAISE_TRAP_RATE:
                    text = rng.choice(PRAISE_TRAPS)
                else:
                    text = rng.choice(TEMPLATES[theme]).format(name=names[pid])
                reviews.append(
                    {
                        "review_id": rid,
                        "product_id": pid,
                        "created_at": (
                            START + timedelta(days=week * 7 + rng.randint(0, 6))
                        ).isoformat(),
                        "rating": rng.randint(*RATING[theme]),
                        "text": text,
                    }
                )
                themes[rid] = theme
    reviews.sort(key=lambda r: (r["created_at"], r["review_id"]))

    graph = {
        "nodes": [
            *(
                {
                    "id": s["supplier_id"],
                    "type": "supplier",
                    "props": {"name": s["name"]},
                }
                for s in suppliers
            ),
            *({"id": f"C:{c}", "type": "category", "props": {"name": c}} for c in cats),
            *(
                {
                    "id": p["product_id"],
                    "type": "product",
                    "props": {
                        "name": p["name"],
                        "category": p["category"],
                        "supplier_id": p["supplier_id"],
                    },
                }
                for p in products
            ),
            *(
                {
                    "id": r["review_id"],
                    "type": "review",
                    "props": {"rating": r["rating"], "created_at": r["created_at"]},
                }
                for r in reviews
            ),
        ],
        "edges": [
            *(
                {
                    "source": p["product_id"],
                    "target": f"C:{p['category']}",
                    "type": "in_category",
                }
                for p in products
            ),
            *(
                {
                    "source": p["product_id"],
                    "target": p["supplier_id"],
                    "type": "supplied_by",
                }
                for p in products
            ),
            *(
                {"source": r["review_id"], "target": r["product_id"], "type": "about"}
                for r in reviews
            ),
        ],
    }
    kind = {
        **{pid: "faulty" for pid in FAULTY},
        DECOY_DELIVERY: "delivery_spike",
        DECOY_STEADY_PRICE: "steady_price_complaints",
    }
    # Grouped by record type. A system never reads this file; only eval does.
    answer_key = {
        "statement": STATEMENT,
        "seed": seed,
        "records": {
            "reviews": [
                {"review_id": r["review_id"], "theme": themes[r["review_id"]]}
                for r in reviews
            ],
            "products": [
                {
                    "product_id": p["product_id"],
                    "problem": p["product_id"] in FAULTY,
                    "kind": kind.get(p["product_id"], "normal"),
                }
                for p in products
            ],
        },
    }
    meta = {
        "statement": STATEMENT,
        "seed": seed,
        "as_of_date": (START + timedelta(days=7 * WEEKS - 1)).isoformat(),
        "params": {
            "first_day": START.isoformat(),
            "weeks": WEEKS,
            "products": N_PRODUCTS,
            "reviews_target": N_REVIEWS_TARGET,
        },
    }
    return {
        "suppliers": suppliers,
        "products": products,
        "reviews": reviews,
        "graph": graph,
        "answer_key": answer_key,
        "meta": meta,
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def generate(seed: int, out: Path) -> dict[str, int]:
    """Write the data dir. Returns row counts.

    out/suppliers.csv products.csv reviews.csv   raw tables
    out/graph.json                                the knowledge graph
    out/meta.json                                 statement, seed, as_of_date, params
    out/_key/answer_key.json                      the truth; systems never read it
    """
    data = build(seed)
    (out / "_key").mkdir(parents=True, exist_ok=True)
    for table in ("suppliers", "products", "reviews"):
        write_csv(out / f"{table}.csv", data[table])
    (out / "graph.json").write_text(json.dumps(data["graph"]), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(data["meta"], indent=1), encoding="utf-8")
    (out / "_key" / "answer_key.json").write_text(
        json.dumps(data["answer_key"], indent=1), encoding="utf-8"
    )
    return {t: len(data[t]) for t in ("suppliers", "products", "reviews")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    args = parser.parse_args()
    counts = generate(args.seed, args.out)
    print(f"seed {args.seed}: " + ", ".join(f"{n} {t}" for t, n in counts.items()))
    print(
        f"wrote {args.out}/: suppliers.csv products.csv reviews.csv graph.json "
        "meta.json _key/answer_key.json"
    )


if __name__ == "__main__":
    main()
