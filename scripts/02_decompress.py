"""Phase 1b: detect compression and, if needed, decompress into data/extracted/.

The original file is never modified. The supplied capture turned out to be an
uncompressed classic pcap (magic d4c3b2a1), so this step is a verified no-op;
it still handles Zstandard (.zst, via the `zstandard` package) and gzip for
other captures.
"""
import _bootstrap  # noqa: F401
import gzip
import shutil

from lidartg import status, paths, pcap
from lidartg.common import load_config, save_json, setup_logging


def main():
    with status.task(__file__.replace('\\','/').split('/')[-1], phase=1, activity='Detect compression; decompress if needed (original untouched)',
                     inputs=['../e1r_20261013_173500.pcap'], outputs=['outputs/reports/02_decompress.json']) as t:
        _main(t)


def _main(t):
    log = setup_logging("02_decompress")
    cfg = load_config("sensor_config")
    src = paths.input_pcap(cfg["input_pcap"])
    fmt = pcap.sniff_format(src)
    result = {"input": str(src), "detected_format": fmt}
    if fmt == "pcap":
        log.info("Input is already an uncompressed classic pcap -> nothing to decompress.")
        result["action"] = "none; decoders read the original read-only"
    elif fmt in ("zstd", "gzip"):
        dst = paths.out_path(f"data/extracted/{src.stem}.pcap", overwrite=False)
        with open(src, "rb") as fi, open(dst, "wb") as fo:
            if fmt == "zstd":
                import zstandard  # optional dependency
                zstandard.ZstdDecompressor().copy_stream(fi, fo)
            else:
                with gzip.open(fi) as gi:
                    shutil.copyfileobj(gi, fo)
        result["action"] = f"decompressed to {dst}; set input_pcap in configs/sensor_config.yaml to it"
        result["decompressed_format"] = pcap.sniff_format(dst)
    else:
        raise SystemExit(f"Unsupported container: {fmt}")
    save_json(result, "outputs/reports/02_decompress.json")
    log.info("%s", result)

    t.check("readable capture format", fmt in ("pcap", "zstd", "gzip"), fmt)


if __name__ == "__main__":
    main()
