"""Run lesson code in a fresh IPython process per notebook, without a server."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

import nbformat

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "notebooks"


def execute(path, output):
    from IPython.core.interactiveshell import InteractiveShell
    from IPython.utils.capture import capture_output

    doc = nbformat.read(path, as_version=4)
    nbformat.validate(doc)
    shell = InteractiveShell.instance()
    count = 0
    for cell in doc.cells:
        if cell.cell_type != "code":
            continue
        count += 1
        with capture_output() as captured:
            result = shell.run_cell(cell.source, store_history=False)
        if not result.success:
            print(f"Failed in {path.name}, code cell {count}", file=sys.stderr)
            result.raise_error()
        if output:
            cell.execution_count = count
            cell.outputs = []
            if captured.stdout:
                cell.outputs.append(nbformat.v4.new_output("stream", name="stdout", text=captured.stdout))
            for item in captured.outputs:
                cell.outputs.append(nbformat.v4.new_output("display_data", data=item.data, metadata=item.metadata))
    if output:
        nbformat.validate(doc)
        nbformat.write(doc, output / path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lessons", type=int, nargs="*", help="Optional lesson numbers")
    parser.add_argument("--output", type=Path, help="Save headless results outside notebooks/")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        execute(args.worker, args.output)
        return
    dest = args.output.resolve() if args.output else None
    if dest == DIRECTORY:
        parser.error("Choose a separate folder for executed copies")
    if dest:
        dest.mkdir(parents=True, exist_ok=True)
    files = sorted(DIRECTORY.glob("*.ipynb"))
    if set(args.lessons) - {int(p.name[:2]) for p in files}:
        parser.error("Unknown lesson number")
    for path in files:
        if args.lessons and int(path.name[:2]) not in args.lessons:
            continue
        print(path.name, flush=True)
        cmd = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--worker", str(path)]
        if dest:
            cmd.extend(["--output", str(dest)])
        subprocess.run(cmd, cwd=DIRECTORY, check=True,
                       env=dict(os.environ, MPLBACKEND="Agg", IPYTHON_HISTFILE=":memory:"))


if __name__ == "__main__":
    main()
