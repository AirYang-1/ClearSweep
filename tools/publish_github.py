"""Publish a new one-file Release from the reviewed public main commit."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

from prepare_publication import ASSETS, DETACHED, REPOSITORY, ROOT, VERSION, prepare, sha256

OWNER = REPOSITORY.partition("/")[0]
REPO_API = f"repos/{REPOSITORY}"
ORIGIN = f"https://github.com/{REPOSITORY}.git"


def run(*arguments):
    result = subprocess.run(
        arguments, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1"),
        timeout=240, check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"{arguments[0]} failed")
    return result.stdout.strip()


def api(gh, endpoint, *arguments):
    return json.loads(run(gh, "api", endpoint, *arguments))


def tag_releases(gh, tag):
    pages = api(gh, f"{REPO_API}/releases", "--paginate", "--slurp")
    return [release for page in pages for release in page if release["tag_name"] == tag]


def anonymous_request(url):
    request = urllib.request.Request(url, headers={"User-Agent": "ClearSweep-release-verification"})
    return urllib.request.urlopen(request, timeout=90)


def release_notes(tag, digest):
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = next((section for section in changelog.split("\n## ") if section.startswith(tag + " ")), None)
    if section is None:
        raise RuntimeError(f"Add a {tag} section to CHANGELOG.md")
    changes = section.partition("\n")[2].strip()
    site = f"https://github.com/{REPOSITORY}"
    return f"""ClearSweep {tag} · Windows 10/11 x64

下载 **ClearSweep.exe** 后从普通桌面双击运行。系统需 .NET Framework 4.8，部分系统操作单独请求授权。

[使用说明]({site}/blob/{tag}/docs/USER_GUIDE.md) · [更新日志]({site}/blob/{tag}/CHANGELOG.md)

{changes}

下载后可用 SHA256SUMS.txt 校验 EXE。第三方许可见 ThirdPartyNotices.txt。

[对应源码]({site}/tree/{tag}) · [下载源码 ZIP]({site}/archive/refs/tags/{tag}.zip)
· [GPL v3 许可证]({site}/releases/download/{tag}/LICENSE)

SHA-256 (ClearSweep.exe): `{digest}`
"""


def verify_assets(assets, expected):
    present = set()
    for asset in assets:
        name = asset["name"]
        if name not in expected or name in present:
            raise RuntimeError(f"Unexpected asset: {name}")
        size, digest = expected[name]
        if asset["size"] != size or asset.get("digest") != "sha256:" + digest:
            raise RuntimeError(f"Asset differs from the local file: {name}")
        present.add(name)
    return present


def main():
    gh = shutil.which("gh") or str(ROOT / "tools/GitHubCLI/gh.exe")
    if not Path(gh).is_file():
        raise RuntimeError("Install GitHub CLI and sign in with gh auth login")
    if Path(run("git", "rev-parse", "--show-toplevel")).resolve() != ROOT.resolve():
        raise RuntimeError("Run the script from the ClearSweep checkout")
    remotes = run("git", "remote").splitlines()
    if not any(run("git", "remote", "get-url", remote) == ORIGIN for remote in remotes):
        raise RuntimeError("Configure a Git remote for the public ClearSweep repository")

    plan = prepare()
    tracked = set(run("git", "ls-files", "--cached").splitlines())
    if tracked != set(plan["publicFiles"]):
        raise RuntimeError("Tracked files differ from the publication allowlist")
    if run("git", "status", "--porcelain", "--untracked-files=all"):
        raise RuntimeError("Review, commit and push the source and release metadata before publishing")
    commit = run("git", "rev-parse", "HEAD")
    tag = f"v{VERSION}"
    notes = release_notes(tag, plan["sha256"])
    names = ASSETS
    if plan["detachedSignature"]:
        names += (DETACHED,)
        notes += "\n本版另附 SHA256SUMS.txt.p7s，用于核对校验清单的独立发布签名。\n"
    if api(gh, "user")["login"].casefold() != OWNER.casefold():
        raise RuntimeError("Unexpected authenticated GitHub account")
    repository = api(gh, REPO_API)
    if repository["full_name"].casefold() != REPOSITORY.casefold() or repository["private"]:
        raise RuntimeError("Expected the public ClearSweep repository")
    if api(gh, f"{REPO_API}/git/ref/heads/main")["object"]["sha"] != commit:
        raise RuntimeError("The reviewed commit must match the remote main branch")

    releases = tag_releases(gh, tag)
    if len(releases) > 1:
        raise RuntimeError(f"More than one release uses {tag}")
    release = next(iter(releases), None)
    if release and not release["draft"]:
        raise RuntimeError(f"{tag} is published; its assets are immutable in this workflow")

    expected = {name: ((ROOT / name).stat().st_size, sha256(ROOT / name)) for name in names}
    if DETACHED in expected and expected[DETACHED][1]!=plan["detachedSignature"]:
        raise RuntimeError("The signature changed after preparation")
    if (ROOT / ASSETS[1]).read_bytes()!=f"{plan['sha256']}  {ASSETS[0]}\n".encode("ascii"):
        raise RuntimeError("The manifest changed after preparation")
    if expected[ASSETS[0]][1] != plan["sha256"]:
        raise RuntimeError("The EXE changed after preparation")
    present = verify_assets(release["assets"], expected) if release else set()

    refs = api(gh, f"{REPO_API}/git/matching-refs/tags/{tag}")
    ref = f"refs/tags/{tag}"
    existing = next((item["object"] for item in refs if item["ref"] == ref), None)
    if existing is None:
        api(gh, f"{REPO_API}/git/refs", "-f", f"ref={ref}", "-f", f"sha={commit}")
    elif existing["type"] != "commit" or existing["sha"] != commit:
        raise RuntimeError("The existing release tag points to a different commit")

    with tempfile.TemporaryDirectory() as directory:
        notes_path = Path(directory) / "release-notes.md"
        notes_path.write_text(notes, encoding="utf-8")
        if release:
            run(gh, "release", "edit", tag, "--repo", REPOSITORY, "--notes-file", str(notes_path))
        else:
            run(gh, "release", "create", tag, "--repo", REPOSITORY, "--verify-tag",
                "--title", f"ClearSweep {tag}", "--draft", "--notes-file", str(notes_path))
    missing = [str(ROOT / name) for name in names if name not in present]
    if missing:
        run(gh, "release", "upload", tag, *missing, "--repo", REPOSITORY)

    uploaded = tag_releases(gh, tag)
    if len(uploaded) != 1 or not uploaded[0]["draft"]:
        raise RuntimeError("Expected exactly one draft release")
    if verify_assets(uploaded[0]["assets"], expected) != set(names):
        raise RuntimeError("Incomplete draft assets")
    run(gh, "release", "edit", tag, "--repo", REPOSITORY, "--draft=false", "--latest")

    with anonymous_request(f"https://api.github.com/{REPO_API}/releases/latest") as response:
        public = json.load(response)
    if public["tag_name"] != tag or public["draft"] or public["prerelease"]:
        raise RuntimeError("The latest public Release does not match the published version")
    if verify_assets(public["assets"], expected) != set(names):
        raise RuntimeError("Incomplete public release assets")
    binary = next(asset for asset in public["assets"] if asset["name"] == ASSETS[0])
    digest = hashlib.sha256()
    size = 0
    with anonymous_request(binary["browser_download_url"]) as response:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    if (size, digest.hexdigest()) != expected[ASSETS[0]]:
        raise RuntimeError("Public download did not match the published EXE")
    report = dict(version=VERSION, sourceCommit=commit, publicRepositoryUrl=f"https://github.com/{REPOSITORY}",
                  releaseUrl=public["html_url"], downloadUrl=binary["browser_download_url"],
                  downloadBytes=size, sha256=digest.hexdigest(), anonymousDownloadVerified=True)
    (ROOT / "publication-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
