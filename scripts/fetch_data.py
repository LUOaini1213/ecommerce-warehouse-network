"""Download the six approved CSV files from the publisher's official repository.

Only these six files are downloaded, always from one pinned commit. Each file is
checked against the git blob hash that GitHub lists for that commit, then its size and
SHA-256 are written to data/raw_manifest.json. The files stay in data/raw, which
git ignores.
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MANIFEST = ROOT / "data" / "raw_manifest.json"

REPOSITORY = "olist/work-at-olist-data"
COMMIT = "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
# file name -> git blob hash at the pinned commit
FILES = {
    "olist_orders_dataset.csv": "8133513ba3bcf576837c47aedd7fd81c5bb110fc",
    "olist_order_items_dataset.csv": "469094c4785f82d594796efe376fd18fdd1596b4",
    "olist_customers_dataset.csv": "247b44f6c4836b354fb90b89f0fb8927a670fa38",
    "olist_sellers_dataset.csv": "173500dec733fff76e2d4ca9eaee8995c481ea34",
    "olist_products_dataset.csv": "e5bd67eb7de63126b6b92aded29221303b124ed0",
    "olist_geolocation_dataset.csv": "6d0de13e907ff7a8235ae6b35d7d15c6feaadeca",
}


def git_blob_hash(path):
    """Hash a file the way git does: 'blob <size>\\0' followed by the content."""
    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def download(url, target):
    part = target.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=120) as response, open(part, "wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    part.replace(target)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, blob in FILES.items():
        target = RAW / name
        if not target.exists() or git_blob_hash(target) != blob:
            url = f"https://raw.githubusercontent.com/{REPOSITORY}/{COMMIT}/datasets/{name}"
            print("downloading", name, flush=True)
            download(url, target)
        if git_blob_hash(target) != blob:
            sys.exit(f"{name}: content does not match the pinned commit")
        rows.append({
            "file": name,
            "bytes": target.stat().st_size,
            "sha256": sha256(target),
            "git_blob": blob,
            "url": f"https://github.com/{REPOSITORY}/blob/{COMMIT}/datasets/{name}",
        })
        print("ok", name, target.stat().st_size)
    manifest = {
        "repository": f"https://github.com/{REPOSITORY}",
        "commit": COMMIT,
        "commit_date": "2022-03-04",
        "licence_in_repository": "MIT (LICENSE file, Copyright (c) 2019 @olist)",
        "licence_on_kaggle": "CC BY-NC-SA 4.0 (https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)",
        "how_we_treat_it": "non-commercial use only; raw rows are never committed",
        "total_bytes": sum(r["bytes"] for r in rows),
        "files": rows,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("total bytes", manifest["total_bytes"])


if __name__ == "__main__":
    main()
