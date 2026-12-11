# data/templates/

The committed pool of text the generator draws from: document templates with
placeholders, and documents a model wrote for you once. It is committed, so every
seed, every team and every judge gets the same pool.

```
data/templates/
  emails/
    late_delivery_01.md       "Hi {customer_name}, order {order_id} was due on {due_date} ..."
    late_delivery_02.md
  notes/
    model_written_0001.md     written once by a model, reviewed, then committed
  manifest.json               optional: which template plants what (kind, label)
```

Rules:

- **The seed picks and fills; nothing is generated during eval.** `data/generate.py`
  chooses templates with `random.Random(seed)` and fills the placeholders from the
  generated rows. It never calls a model, so `make data` is fast, free and the same
  every time.
- **Write model documents once, here.** If you want model-written text, write a
  small script (keep it in `data/`, run it by hand), review what it wrote, and commit
  the files. Record the model and the prompt in `manifest.json`.
- **Plant the truth on purpose.** A template that carries a label (late, fraud,
  complaint) says so in `manifest.json`, and the generator writes that label to the
  answer key, never into the document folder.
- **Include traps**: documents that look like a positive but are not, and positives
  written without the obvious keyword.
- Keep it small: tens to a few hundred files.
