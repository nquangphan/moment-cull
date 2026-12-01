"""Collect installed license notices and a manifest for the packaged architecture."""
import importlib.metadata as md
import json
import shutil
import subprocess
import sys
from pathlib import Path

repo,runtime,arch=map(Path,sys.argv[1:4])
output=runtime/"third-party-notices"
output.mkdir(parents=True,exist_ok=True)
inventory={}
patterns=("license","licence","copying","notice","copyright","licensing")


def save(name,files,licenses,version):
    dest=output/name
    collected=[]
    for index,file in enumerate(files):
        if not file.is_file() or file.stat().st_size>4_000_000:
            continue
        dest.mkdir(exist_ok=True)
        copy=dest/f"{index:02d}-{file.name}"
        shutil.copyfile(file,copy)
        collected.append(str(copy.relative_to(output)))
    inventory[name]=dict(version=version,declared=licenses,files=collected)


def match(path):
    return path.name.casefold().startswith(patterns)


site=runtime/"python/lib/python3.11/site-packages"
for dist in md.distributions(path=[str(site)]):
    meta=dist.metadata
    name=meta["Name"]
    licenses=meta.get("License-Expression") or meta.get("License") or meta.get_all("Classifier",[])
    files=[Path(dist.locate_file(f)) for f in (dist.files or []) if match(f) and
           (".dist-info/" in str(f) or len(f.parts)<=3)]
    save("python-"+name,files,licenses,dist.version)
desktop=repo/"apps/desktop"
for path,data in json.loads((desktop/"package-lock.json").read_text())["packages"].items():
    folder=desktop/path
    if not path or data.get("dev") or not folder.is_dir():
        continue
    save("npm-"+path.removeprefix("node_modules/").replace("/","-"),[f for f in folder.iterdir() if match(f)],
         data.get("license"),data["version"])
rust=desktop/"src-tauri"
target = "aarch64-apple-darwin" if str(arch)=="arm64" else "x86_64-apple-darwin"
cargo=json.loads(subprocess.check_output(["cargo","metadata","--locked","--format-version","1","--filter-platform",target],cwd=rust))
for crate in cargo["packages"]:
    if not crate["source"]:
        continue
    folder=Path(crate["manifest_path"]).parent
    save("rust-"+crate["name"]+"-"+crate["version"],[f for f in folder.iterdir() if match(f)],
         crate["license"] or crate["license_file"],crate["version"])

(output/"inventory.json").write_text(json.dumps(inventory,indent=2,sort_keys=True)+"\n")
