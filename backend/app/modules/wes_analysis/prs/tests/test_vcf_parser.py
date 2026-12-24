import gzip
import struct
import time
import tracemalloc
import zlib

import pytest
from fastapi import HTTPException

from app.modules.wes_analysis.prs import router as prs_router_module
from app.modules.wes_analysis.prs.vcf_parser import (
    detect_vcf_build,
    get_vcf_sample_id,
    parse_vcf,
    parse_vcf_with_stats,
)


def _vcf_text(
    records,
    *,
    sample_columns="S1",
    reference="GRCh38",
    extra_header="",
):
    header = (
        "##fileformat=VCFv4.2\n"
        f"##reference={reference}\n"
        f"{extra_header}"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t"
        f"{sample_columns}\n"
    )
    body = "".join(f"{record}\n" for record in records)
    return header + body


def _write_gzip(path, text):
    with gzip.open(path, "wb") as file:
        file.write(text.encode("utf-8"))


def _bgzf_block(data: bytes) -> bytes:
    compressor = zlib.compressobj(
        level=6,
        method=zlib.DEFLATED,
        wbits=-15,
    )
    compressed = compressor.compress(data) + compressor.flush()

    # Total BGZF block size = 18-byte header + payload + 8-byte trailer.
    # BSIZE stores total size minus 1.
    block_size = len(compressed) + 25
    header = struct.pack(
        "<BBBBIBBH",
        31, 139, 8, 4, 0, 0, 255, 6,
    )
    extra = b"BC" + struct.pack("<HH", 2, block_size)
    trailer = struct.pack(
        "<II",
        zlib.crc32(data) & 0xFFFFFFFF,
        len(data) & 0xFFFFFFFF,
    )
    return header + extra + compressed + trailer


def _write_bgzf(path, text, chunk_size=128):
    data = text.encode("utf-8")
    blocks = [
        _bgzf_block(data[index:index + chunk_size])
        for index in range(0, len(data), chunk_size)
    ]
    blocks.append(_bgzf_block(b""))
    path.write_bytes(b"".join(blocks))


@pytest.mark.parametrize(
    "writer",
    [_write_gzip, _write_bgzf],
    ids=["plain-gzip", "bgzf"],
)
def test_parse_real_gzip_and_bgzf_vcf(tmp_path, writer):
    vcf_path = tmp_path / "sample.vcf.gz"
    writer(
        vcf_path,
        _vcf_text(
            [
                "1\t100\trs1\tA\tG\t.\tPASS\t.\tGT\t0/1",
                "1\t200\trs2\tC\tT\t.\tPASS\t.\tGT\t1/1",
            ],
        ),
    )

    assert detect_vcf_build(str(vcf_path)) == "GRCh38"

    variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        positions=[("1", 100)],
    )

    assert variants == [
        {
            "chrom": "1",
            "pos": 100,
            "id": "rs1",
            "ref": "A",
            "alt": "G",
            "genotype": "0/1",
        }
    ]


def test_single_sample_and_multi_sample_header_handling(tmp_path):
    single_path = tmp_path / "single.vcf.gz"
    _write_gzip(
        single_path,
        _vcf_text(
            ["1\t100\trs1\tA\tG\t.\tPASS\t.\tGT\t0/1"],
            sample_columns="S1",
        ),
    )
    assert get_vcf_sample_id(single_path) == "S1"

    multi_path = tmp_path / "multi.vcf.gz"
    _write_gzip(
        multi_path,
        _vcf_text(
            ["1\t100\trs1\tA\tG\t.\tPASS\t.\tGT\t0/1\t0/0"],
            sample_columns="S1\tS2",
        ),
    )

    with pytest.raises(ValueError, match="multiple samples"):
        get_vcf_sample_id(multi_path)

    with pytest.raises(ValueError, match="multiple samples"):
        parse_vcf(
            str(multi_path),
            sample_id="S1",
            positions=[("1", 100)],
        )

    with pytest.raises(HTTPException) as exc_info:
        prs_router_module._get_vcf_sample_id(multi_path)

    assert exc_info.value.status_code == 400
    assert "multiple samples" in exc_info.value.detail


def test_no_sample_header_is_rejected(tmp_path):
    vcf_path = tmp_path / "sites_only.vcf.gz"
    _write_gzip(
        vcf_path,
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        "1\t100\trs1\tA\tG\t.\tPASS\t.\n",
    )

    with pytest.raises(ValueError, match="No sample ID"):
        get_vcf_sample_id(vcf_path)


@pytest.mark.parametrize(
    "vcf_chrom,requested_chrom",
    [("chr1", "1"), ("1", "chr1")],
)
def test_position_lookup_normalizes_chr_prefix(
    tmp_path,
    vcf_chrom,
    requested_chrom,
):
    vcf_path = tmp_path / "chrom.vcf.gz"
    _write_gzip(
        vcf_path,
        _vcf_text(
            [
                f"{vcf_chrom}\t100\trs1\tA\tG\t.\tPASS\t.\tGT\t0/1",
                f"{vcf_chrom}\t200\trs2\tC\tT\t.\tPASS\t.\tGT\t1/1",
            ],
            extra_header=(
                f"##contig=<ID={vcf_chrom},length=248956422>\n"
            ),
        ),
    )

    variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        positions=[(requested_chrom, 100)],
    )

    assert len(variants) == 1
    assert variants[0]["chrom"] == vcf_chrom
    assert variants[0]["pos"] == 100
    assert variants[0]["genotype"] == "0/1"


def test_rsid_lookup_handles_semicolon_separated_ids(tmp_path):
    vcf_path = tmp_path / "rsid.vcf.gz"
    _write_gzip(
        vcf_path,
        _vcf_text(
            [
                "1\t100\trs1;rs2\tA\tG\t.\tPASS\t.\tGT\t0/1",
                "1\t200\trs3\tC\tT\t.\tPASS\t.\tGT\t1/1",
                "1\t300\t.\tG\tA\t.\tPASS\t.\tGT\t0/0",
            ],
        ),
    )

    variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        rsids=["rs2", "rs3"],
    )

    assert [variant["id"] for variant in variants] == [
        "rs1;rs2",
        "rs3",
    ]
    assert [variant["pos"] for variant in variants] == [100, 200]


def test_missing_gt_and_multiallelic_alt_are_preserved(tmp_path):
    vcf_path = tmp_path / "gt.vcf.gz"
    _write_gzip(
        vcf_path,
        _vcf_text(
            [
                "1\t100\trsMISSING\tA\tG\t.\tPASS\t.\tGT\t./.",
                "1\t200\trsMULTI\tA\tC,G\t.\tPASS\t.\tGT\t0/2",
                "1\t300\trsNOGT\tA\tG\t.\tPASS\t.\tDP\t12",
                "1\t400\trsGT_NOT_FIRST\tA\tG\t.\tPASS\t.\tDP:GT\t12",
            ],
        ),
    )

    variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        positions=[
            ("1", 100),
            ("1", 200),
            ("1", 300),
            ("1", 400),
        ],
    )

    assert [variant["genotype"] for variant in variants] == [
        "./.",
        "0/2",
        ".",
        ".",
    ]
    assert variants[1]["alt"] == "C,G"


def test_malformed_lines_are_skipped_and_counted(tmp_path):
    vcf_path = tmp_path / "malformed.vcf.gz"
    _write_gzip(
        vcf_path,
        _vcf_text(
            [
                "1\t100\trsOK\tA\tG\t.\tPASS\t.\tGT\t0/1",
                "1\tnot_an_int\trsBADPOS\tA\tG\t.\tPASS\t.\tGT\t0/1",
                "1\t200\trsTRUNC\tA\tG",
                "1\t300\trsEXTRA\tA\tG\t.\tPASS\t.\tGT\t0/1\textra",
                "1\t0\trsZEROPOS\tA\tG\t.\tPASS\t.\tGT\t0/1",
                "1\t400\trsNOALT\tA\t\t.\tPASS\t.\tGT\t0/1",
                "",
                "1\t500\trsOK2\tC\tT\t.\tPASS\t.\tGT\t1/1",
            ],
        ),
    )

    variants, stats = parse_vcf_with_stats(
        str(vcf_path),
        sample_id="S1",
        positions=[("1", 100), ("1", 500)],
    )

    assert [variant["pos"] for variant in variants] == [100, 500]
    assert stats["records_scanned"] == 7
    assert stats["malformed_lines"] == 5

    plain_variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        positions=[("1", 100), ("1", 500)],
    )
    assert plain_variants == variants


def test_empty_vcf_header_only_returns_empty_list(tmp_path):
    vcf_path = tmp_path / "empty.vcf.gz"
    _write_gzip(vcf_path, _vcf_text([]))

    variants, stats = parse_vcf_with_stats(
        str(vcf_path),
        sample_id="S1",
        positions=[("1", 100)],
    )

    assert variants == []
    assert stats == {
        "records_scanned": 0,
        "malformed_lines": 0,
    }


def test_parse_200000_record_vcf_timing_and_memory(tmp_path):
    vcf_path = tmp_path / "large.vcf.gz"

    with gzip.open(
        vcf_path,
        "wt",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write("##fileformat=VCFv4.2\n")
        file.write("##reference=GRCh38\n")
        file.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n"
        )
        for start in range(1, 200_001, 5_000):
            end = min(start + 5_000, 200_001)
            batch = []
            for pos in range(start, end):
                variant_id = "rs150000" if pos == 150_000 else "."
                batch.append(
                    f"1\t{pos}\t{variant_id}\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
                )
            file.writelines(batch)

    tracemalloc.start()
    started = time.perf_counter()
    variants = parse_vcf(
        str(vcf_path),
        sample_id="S1",
        positions=[
            ("1", 1),
            ("1", 100_000),
            ("1", 200_000),
        ],
        rsids=["rs150000"],
    )
    elapsed = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(
        "\nTIMING parse_vcf 200,000 records: "
        f"elapsed={elapsed:.3f}s "
        f"peak_memory={peak_bytes / 1024:.1f}KiB"
    )

    assert [variant["pos"] for variant in variants] == [
        1,
        100_000,
        150_000,
        200_000,
    ]
    assert elapsed < 30.0
    assert peak_bytes < 10 * 1024 * 1024
