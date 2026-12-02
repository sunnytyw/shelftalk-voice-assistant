# Private catalog

The primary source is PromptCloud's *Amazon Product Dataset 2020*, a January 2020 snapshot (10,002 products, CC0). We use its public cleaned mirror on Hugging Face. The catalog holds **6,546 catalog records**: every Toys & Games row that has an ASIN and one listed price, plus the 48 records from our first submission. The original 48 document IDs remain available. The 6,546 records contain 6,545 distinct ASINs. Two source records share the same Tiny Tukkins bunny ASIN.

Rebuild it with:

```bash
python catalog.py --csv data/raw/amazon_product_data_cleaned.csv --toys   # select and pin the rows
python catalog.py                                                       # rebuild from the pinned rows
```

The first command writes the selected rows to `source_slice.json`, so anyone can rebuild the same catalog without downloading the CSV. Each row keeps:
- the original unique ID, ASIN and title
- the category path and source price string
- the model number when listed
- the manufacturer's recommended age when listed
- the first 600 characters of the "About this item" text
- a product URL

The source has no usable star ratings, reviews or ingredient lists, so we never show or infer them. Brand comes from a short, conservative list of title prefixes; other brands are left missing. The primary key is the original ID, and a citation prepends `amz20-` to it.

**Ages.** 4,763 records (73%) carry a manufacturer recommended age, written without spaces in the source ("36months-15years", "3yearsandup"). We parse the minimum and maximum age in years. When a shopper names a child's age ("for a 6 year old"), search keeps only products whose age range is known and includes that age. Products with no age label are left out of age-filtered results.

**Prices and units.** Prices are in US dollars. A piece count is taken only from titles that give a number followed by "piece" or "pc". The UI compares puzzles by price per 100 pieces. Bundles, sizes and variants must pass an identity check before a live price is compared with a catalog price.

**Index.** `catalog.py` stores two vectors per product in SQLite (27 MB). The main one is an all-MiniLM-L6-v2 sentence embedding of the title, category path and listed features, run with ONNX Runtime from a pinned, hash-checked revision (`embeddings.py`). The second is a TF–IDF + 100-dimensional SVD (LSA) vector over a 20,000-term vocabulary, which we keep for the ablation.

A search scores each product as 0.65 × embedding similarity + 0.35 × keyword coverage. A product becomes a candidate if:
- its similarity is at least 0.45, or
- its title contains every query word and its similarity is at least 0.35.

When some titles contain every query word, only those are shown. Price, price range, brand, piece count, child's age, required words and exclusions are hard filters that run first. An exact scan of 6,546 vectors takes a few milliseconds, so we use no approximate index.

- [Assigned Kaggle dataset and CC0 data card](https://www.kaggle.com/datasets/promptcloud/amazon-product-dataset-2020)
- [Cleaned mirror and dataset viewer](https://huggingface.co/datasets/calmgoose/amazon-product-data-2020)
