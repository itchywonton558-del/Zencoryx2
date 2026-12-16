"""CI helper: decide whether a refresh produced a change worth committing.
Commit when any official data/table changed, or when the build result changed (e.g. rebuilt ->
FAILED CLOSED). Timestamp-only changes (status.json, manifest.json, page banners) are skipped."""
import json
import os
import subprocess

NOISE = {"nbaref/data/status.json", "nbaref/data/manifest.json"}


def main() -> None:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", "nbaref"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    paths = [line[3:] for line in out]
    meaningful = [p for p in paths if p not in NOISE and not (p.endswith(".html") and p.count("/") == 1)]
    prev = subprocess.run(["git", "show", "HEAD:nbaref/data/status.json"], capture_output=True, text=True)
    prev_result = json.loads(prev.stdout).get("result") if prev.returncode == 0 else None
    with open("nbaref/data/status.json", encoding="utf-8") as f:
        cur_result = json.load(f).get("result")
    commit = bool(meaningful) or prev_result != cur_result
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as f:
        f.write(f"commit={'true' if commit else 'false'}\n")
    print(f"meaningful changes: {len(meaningful)} {meaningful[:10]}; result: {prev_result!r} -> {cur_result!r}; commit={commit}")


if __name__ == "__main__":
    main()
