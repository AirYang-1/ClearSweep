"""Metadata for read-only model families and independent-file eligibility."""
from pathlib import PureWindowsPath as Path
import os
import re

KINDS = {"checkpoint":"主模型", "lora":"LoRA", "embedding":"Embedding", "vae":"VAE",
         "diffusion":"扩散模型", "encoder":"文本编码器", "control":"ControlNet", "upscaler":"放大模型",
         "manifest":"模型层", "unassigned":"未关联数据块", "repository":"快照库"}
COMFY_DIRS = {"checkpoints","loras","embeddings","vae","diffusion_models","unet","text_encoders","clip","controlnet","upscale_models"}
STANDALONE = {"checkpoint":"checkpoints","lora":"loras","embedding":"embeddings","vae":"vae"}
MODEL_FILE = re.compile(r"(?:[._-][0-9]+-of-|[._-](?:part|shard)[._-]?[0-9]+|[._-][0-9]{5,})",re.I)
MODEL_WARNING = "模型、分片或模型库文件，请在 AI 模型中核对"
INVALID = "模型族或文件引用信息不完整，请重新扫描。"
COUNTS = {"files","missing","expected","shards","snapshots","sharedFiles"}
TOTALS = {"counted","sharedBytes","bytes"}
FIELDS = COUNTS | TOTALS | {"provider","kind","family","incomplete","members"}


def protected(path):
    """Match the native disk/duplicate/download shield. Does not resolve links."""
    target=Path(path)
    if (target.suffix.lower() in {".safetensors",".gguf",".ckpt",".onnx",".sft"}
            or target.name.lower().endswith(".safetensors.index.json")
            or (target.suffix.lower() in {".pt",".pth",".bin"} and MODEL_FILE.search(target.name))):
        return True
    folders=[part.casefold() for part in target.parent.parts]
    if any(part.startswith("models--") or (part=="models" and folders[i+1] in COMFY_DIRS|{"blobs","manifests"})
           for i,part in enumerate(folders[:-1])):
        return True
    if folders and folders[-1].startswith("models--"):
        return True
    home=Path(os.environ.get("USERPROFILE",""))
    def resolve(key, default):
        value=Path(os.environ.get(key,""))
        return value if value.is_absolute() and len(value.drive)==2 and len(value.parts)>1 else default
    return any(target.is_relative_to(root) for root in (
        resolve("OLLAMA_MODELS",home/".ollama"/"models"),
        resolve("HF_HUB_CACHE",resolve("HF_HOME",home/".cache"/"huggingface")/"hub")))


def valid(row):
    info=row.get("modelInfo")
    if (not isinstance(info,dict) or set(info)!=FIELDS
            or not all(isinstance(info[key],str) and info[key] for key in ("family","kind","provider"))
            or not all(type(info[k]) is int and 0<=info[k]<=999999 for k in COUNTS)
            or not all(type(info[k]) is int and 0<=info[k]<2**63 for k in TOTALS)
            or type(info["incomplete"]) is not bool or not isinstance(info["members"],list)):
        return False
    kind=info["kind"]
    allowed={"ollama":{"manifest","unassigned"},"hub":{"repository"},
             "comfy":KINDS.keys()-{"repository","manifest","unassigned"}}
    if (kind not in allowed.get(info["provider"],()) or row.get("type")!=info["family"]
            or info["files"]>25000 or info["sharedFiles"]>info["files"]
            or max(info["counted"],info["sharedBytes"])>info["bytes"]
            or info["bytes"]-info["counted"]>info["sharedBytes"]
            or (row["measured"] and row["bytes"]!=info["bytes"])
            or info["missing"] and not info["incomplete"]
            or info["shards"]>info["expected"]
            or not min(info["files"],1)<=len(info["members"])<=min(info["files"],48)):
        return False
    for part in info["members"]:
        if (not isinstance(part,dict) or set(part)!={"name","bytes","references","shared"}
                or not isinstance(part["name"],str) or not part["name"]
                or type(part["bytes"]) is not int or not 0<=part["bytes"]<=info["bytes"]
                or type(part["references"]) is not int or not 1<=part["references"]<2**31
                or type(part["shared"]) is not bool or part["shared"]!=(part["references"]>1)):
            return False
    previews=info["members"]
    for key,value in (("bytes",sum(p["bytes"] for p in previews)),
                      ("sharedBytes",sum(p["bytes"] for p in previews if p["shared"])),
                      ("sharedFiles",sum(p["shared"] for p in previews))):
        if value>info[key] or (len(previews)==info["files"] and value!=info[key]):
            return False
    if row.get("canClean"):
        path=Path(row["path"])
        return (kind in STANDALONE and info["files"]==1 and not info["incomplete"] and not info["sharedFiles"]
                and not info["expected"] and not info["shards"] and not info["snapshots"]
                and info["bytes"]>0 and info["counted"]==info["bytes"]
                and path.name==info["family"]==previews[0]["name"] and not MODEL_FILE.search(path.name)
                and path.suffix.lower()==".safetensors" and path.parent.name.lower()==STANDALONE[kind]
                and path.parent.parent.name.lower()=="models" and path.is_absolute())
    return True


def detail(row, size):
    info=row["modelInfo"]
    return dict(info, category=KINDS[info["kind"]],path=row["path"],reason=row["reason"],
                clean=row["canClean"],app=row["app"],size=size(info["bytes"]),
                shareSize=size(info["sharedBytes"]),addedSize=size(info["counted"]),
                members=[dict(part,size=size(part["bytes"])) for part in info["members"]])
