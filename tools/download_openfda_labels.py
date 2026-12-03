"""
Download every FDA drug label from openFDA's bulk files (free, public).

Saves zip files into data/raw/openfda_label/. Safe to re-run: finished files are
skipped and an interrupted file is downloaded again.

Usage (from the repo root):
    python tools/download_openfda_labels.py
Uses only the Python standard library.
"""
import json
import os
import sys
import time
import urllib.request

MANIFEST = "https://api.fda.gov/download.json"
OUT = os.path.join("data", "raw", "openfda_label")


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "TrustMed/2.0 (portfolio project)"})
    return urllib.request.urlopen(req, timeout=timeout)


def main():
    os.makedirs(OUT, exist_ok=True)
    print("Reading the openFDA download list...")
    manifest = json.load(fetch(MANIFEST))
    label = manifest["results"]["drug"]["label"]
    parts = label["partitions"]
    total_mb = sum(float(p.get("size_mb", 0)) for p in parts)
    print(f"{len(parts)} files, about {total_mb:,.0f} MB in total "
          f"(export date {label.get('export_date', '?')})")
    with open(os.path.join(OUT, "manifest.json"), "w") as fh:
        json.dump(label, fh, indent=2)

    for k, p in enumerate(parts, 1):
        url = p["file"]
        name = url.rsplit("/", 1)[-1]
        path = os.path.join(OUT, name)
        if os.path.exists(path):
            print(f"[{k}/{len(parts)}] {name}: already downloaded")
            continue
        tmp = path + ".part"
        for attempt in range(1, 4):
            try:
                start = time.time()
                with fetch(url, timeout=120) as resp, open(tmp, "wb") as fh:
                    size = int(resp.headers.get("Content-Length") or 0)
                    done = 0
                    while chunk := resp.read(1 << 20):
                        fh.write(chunk)
                        done += len(chunk)
                        if size:
                            print(f"\r[{k}/{len(parts)}] {name}: {done / 2**20:,.0f} / "
                                  f"{size / 2**20:,.0f} MB", end="", flush=True)
                os.replace(tmp, path)
                print(f"\r[{k}/{len(parts)}] {name}: done ({done / 2**20:,.0f} MB, "
                      f"{time.time() - start:.0f} s)            ")
                break
            except Exception as e:  # noqa: BLE001
                print(f"\n  attempt {attempt} failed: {e}")
                time.sleep(10 * attempt)
        else:
            sys.exit(f"Could not download {name}. Run the script again later to continue.")
    print(f"\nAll files are in {OUT}")


if __name__ == "__main__":
    main()
