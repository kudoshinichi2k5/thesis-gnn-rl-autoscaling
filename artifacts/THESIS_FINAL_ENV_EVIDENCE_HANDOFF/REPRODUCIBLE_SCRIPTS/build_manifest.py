from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parents[1]
rows = []
for path in sorted(root.rglob("*")):
    if path.is_file() and path.name != "SHA256_MANIFEST.json":
        rows.append({
            "path": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        })
payload = {
    "schema": "sha256-manifest-v1",
    "source_notebook": "notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb",
    "source_notebook_sha256": "86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec",
    "files": rows,
}
(root / "SHA256_MANIFEST.json").write_text(
    json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(f"manifest_files={len(rows)}")
