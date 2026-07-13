#!/usr/bin/env python3
import os

import chromadb


def main():
    print("Scanning MemPalace for obsolete dead files...")
    palace_dir = os.path.expanduser("~/.mempalace/palace")
    if not os.path.exists(palace_dir):
        print(f"Warning: MemPalace not found at {palace_dir}")
        return

    try:
        client = chromadb.PersistentClient(path=palace_dir)
        collection = client.get_or_create_collection("mempalace_drawers")

        total = collection.count()
        if total == 0:
            print("MemPalace is currently empty.")
            return

        obsolete_ids = []
        obsolete_paths = set()
        page_size = 500
        for offset in range(0, total, page_size):
            page = collection.get(
                include=["metadatas"],
                limit=page_size,
                offset=offset,
            )
            ids = page.get("ids") or []
            metadatas = page.get("metadatas") or []
            for doc_id, meta in zip(ids, metadatas):
                if meta is None:
                    continue
                src = meta.get("source_file")
                if src and src.startswith("/") and not os.path.exists(src):
                    obsolete_ids.append(doc_id)
                    obsolete_paths.add(src)

        if obsolete_ids:
            chunk_size = 100
            for i in range(0, len(obsolete_ids), chunk_size):
                chunk = obsolete_ids[i : i + chunk_size]
                collection.delete(ids=chunk)
            print(f"Successfully deleted {len(obsolete_ids)} obsolete drawers from MemPalace.")
            print("Paths removed from Palace memory:")
            for p in sorted(list(obsolete_paths)):
                print(f"  - {p}")
        else:
            print("MemPalace is clean. No obsolete drawers found.")

    except Exception as e:
        print(f"Failed to scan MemPalace: {e}")


if __name__ == "__main__":
    main()
