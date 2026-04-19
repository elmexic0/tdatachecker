import argparse
import asyncio
import logging
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message="coroutine .* was never awaited")
warnings.filterwarnings("ignore", category=RuntimeWarning)


def _silence_unraisable(unraisable):
    exc = unraisable.exc_value
    if isinstance(exc, RuntimeError) and "GeneratorExit" in str(exc):
        return
    if isinstance(exc, GeneratorExit):
        return
    sys.__unraisablehook__(unraisable)


sys.unraisablehook = _silence_unraisable

from dotenv import load_dotenv

from src.checker import Bucket, run_batch
from src.discover import discover
from src.proxy import ProxyPool, load as load_proxies
from src.report import distribute, write_summary
from src.ui import Dashboard

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")


def parse_args():
    p = argparse.ArgumentParser(description="Telegram .session / tdata checker")
    p.add_argument("--input", "-i", default=str(ROOT / "input"))
    p.add_argument("--output", "-o", default=str(ROOT / "results"))
    p.add_argument("--proxies", default=str(ROOT / "proxies.txt"))
    p.add_argument("--threads", "-t", type=int, default=5)
    p.add_argument("--move", action="store_true")
    p.add_argument("--api-id", type=int, default=int(os.environ.get("TG_API_ID", "0")))
    p.add_argument("--api-hash", default=os.environ.get("TG_API_HASH", ""))
    p.add_argument("--verbose", "-v", action="store_true")
    return p.parse_args()


async def run(args):
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.CRITICAL,
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    if not args.verbose:
        for noisy in ("telethon", "opentele", "asyncio", "src.checker"):
            logging.getLogger(noisy).setLevel(logging.CRITICAL)
        logging.getLogger().setLevel(logging.CRITICAL)

    if not args.api_id or not args.api_hash:
        print("Need --api-id and --api-hash (or TG_API_ID / TG_API_HASH env vars).")
        print("Get them at https://my.telegram.org -> API development tools")
        return 2

    input_dir = Path(args.input)
    accounts = discover(input_dir)
    if not accounts:
        print(f"No .session files or tdata folders found in {input_dir}.")
        return 2

    proxies = load_proxies(Path(args.proxies))
    pool = ProxyPool(proxies)

    with Dashboard(total=len(accounts), accounts=len(accounts), proxies=len(proxies), threads=args.threads) as dash:
        results = await run_batch(accounts, pool, args.api_id, args.api_hash, args.threads, on_done=dash.update)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    distribute(results, output_dir, move=args.move)
    write_summary(results, output_dir)

    counts = {b: sum(1 for r in results if r.bucket == b) for b in Bucket}
    print()
    print("Done:")
    print(f"  Valid:        {counts[Bucket.VALID]}")
    print(f"  Valid Prem:   {counts[Bucket.VALID_PREM]}")
    print(f"  Valid Gifts:  {counts[Bucket.VALID_GIFTS]}")
    print(f"  Invalid:      {counts[Bucket.INVALID]}")
    print(f"  Errors:       {counts[Bucket.ERROR]}")
    print(f"\nOutput -> {output_dir}")
    return 0


def main():
    args = parse_args()
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
