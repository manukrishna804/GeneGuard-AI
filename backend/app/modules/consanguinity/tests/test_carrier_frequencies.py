from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.modules.consanguinity.carrier_frequencies import (
    ENV_CARRIER_FREQUENCIES,
    CarrierFrequencyError,
    load_carrier_frequencies,
)


HEADER = "gene,population,carrier_frequency,source,version"


def _write_csv(tmp_path: Path, text: str, name: str = "freqs.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_load_carrier_frequencies_valid_rows_and_lookup(
    tmp_path: Path,
) -> None:
    text = (
        "\ufeffgene,population,carrier_frequency,source,version,"
        "detection_rate,note\n"
        "CFTR,European,0.04,gnomAD,2026.1,0.9,well covered\n"
        "HBB,African,0.01,user-curated,1.0,,\n"
    )
    path = _write_csv(tmp_path, text)

    table = load_carrier_frequencies(path)

    assert table.is_empty is False
    assert table.row_count == 2
    assert table.file_name == "freqs.csv"
    assert table.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert table.versions == ["1.0", "2026.1"]
    assert table.populations() == ["African", "European"]
    assert table.population_count() == 2
    assert table.has_gene("cftr") is True
    assert table.has_gene(" missing ") is False
    assert table.populations_for(" cftr ") == ["European"]

    record = table.lookup(" cftr ", " EUROPEAN ")
    assert record is not None
    assert record.gene == "CFTR"
    assert record.population == "European"
    assert record.carrier_frequency == pytest.approx(0.04)
    assert record.detection_rate == pytest.approx(0.9)
    assert record.source == "gnomAD"
    assert record.version == "2026.1"
    assert record.note == "well covered"

    hbb = table.lookup("HBB", "african")
    assert hbb is not None
    assert hbb.detection_rate is None
    assert hbb.note is None
    assert table.lookup("HBB", "European") is None
    assert table.lookup(None, "European") is None
    assert table.source_description() == (
        "freqs.csv (versions: 1.0, 2026.1)"
    )


def test_load_carrier_frequencies_minimum_columns_only(
    tmp_path: Path,
) -> None:
    path = _write_csv(
        tmp_path,
        f"{HEADER}\nCFTR,European,0.04,gnomAD,2026.1\n",
        name="minimal.csv",
    )
    table = load_carrier_frequencies(path)
    record = table.lookup("CFTR", "European")
    assert record is not None
    assert record.detection_rate is None
    assert table.source_description() == "minimal.csv (version 2026.1)"


def test_load_carrier_frequencies_unset_env_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV_CARRIER_FREQUENCIES, raising=False)
    table = load_carrier_frequencies()
    assert table.is_empty is True
    assert table.row_count == 0
    assert table.file_name is None
    assert table.source_description() is None
    from_empty_env = load_carrier_frequencies(environ={})
    assert from_empty_env.is_empty is True
    assert from_empty_env.row_count == 0


def test_load_carrier_frequencies_blank_env_is_empty() -> None:
    table = load_carrier_frequencies(
        environ={ENV_CARRIER_FREQUENCIES: "   "}
    )
    assert table.is_empty is True


def test_load_carrier_frequencies_env_path_loaded(
    tmp_path: Path,
) -> None:
    path = _write_csv(tmp_path, f"{HEADER}\nCFTR,European,0.04,s,v\n")
    table = load_carrier_frequencies(
        environ={ENV_CARRIER_FREQUENCIES: str(path)}
    )
    assert table.row_count == 1
    assert table.file_name == "freqs.csv"

    override = load_carrier_frequencies(
        path,
        environ={ENV_CARRIER_FREQUENCIES: str(tmp_path / "missing.csv")},
    )
    assert override.row_count == 1


def test_load_carrier_frequencies_missing_file_is_safe(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "secret_dir" / "missing.csv"
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(missing)
    message = str(error.value)
    assert "missing.csv" in message
    assert "not found" in message
    assert str(tmp_path) not in message
    assert "secret_dir" not in message


def test_load_carrier_frequencies_missing_columns_and_duplicates(
    tmp_path: Path,
) -> None:
    missing = _write_csv(
        tmp_path,
        "gene,population,carrier_frequency,source\n"
        "CFTR,European,0.04,s\n",
        name="missing_col.csv",
    )
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(missing)
    assert "missing_col.csv" in str(error.value)
    assert "version" in str(error.value)

    duplicate_header = _write_csv(
        tmp_path,
        "gene,population,population,carrier_frequency,source,version\n",
        name="dup_header.csv",
    )
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(duplicate_header)
    assert "duplicate" in str(error.value)

    empty = _write_csv(tmp_path, "\n# only a comment\n", name="empty.csv")
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(empty)
    assert "empty.csv" in str(error.value)
    assert "header" in str(error.value)


def test_load_carrier_frequencies_duplicate_gene_population_fails(
    tmp_path: Path,
) -> None:
    path = _write_csv(
        tmp_path,
        f"{HEADER}\n"
        "CFTR,European,0.04,s,v\n"
        "cftr,european,0.05,s,v\n",
    )
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(path)
    message = str(error.value)
    assert "freqs.csv" in message
    assert "line 3" in message
    assert "duplicate" in message
    assert "line 2" in message


@pytest.mark.parametrize(
    ("row", "fragment"),
    [
        (",European,0.04,s,v", "gene"),
        ("CFTR,,0.04,s,v", "population"),
        ("CFTR,European,0,s,v", "carrier_frequency"),
        ("CFTR,European,1,s,v", "carrier_frequency"),
        ("CFTR,European,-0.01,s,v", "carrier_frequency"),
        ("CFTR,European,abc,s,v", "carrier_frequency"),
        ("CFTR,European,nan,s,v", "carrier_frequency"),
        ("CFTR,European,inf,s,v", "carrier_frequency"),
        ("CFTR,European,0.04,,v", "source"),
        ("CFTR,European,0.04,s,", "version"),
        ("CFTR,European,0.04,s,v,1", "detection_rate"),
        ("CFTR,European,0.04,s,v,-0.1", "detection_rate"),
        ("CFTR,European,0.04,s,v,abc", "detection_rate"),
        ("CFTR,European,0.04,s,v,0.9,note,extra", "columns"),
    ],
)
def test_load_carrier_frequencies_invalid_row_fails_whole_file(
    tmp_path: Path,
    row: str,
    fragment: str,
) -> None:
    path = _write_csv(
        tmp_path,
        f"{HEADER},detection_rate,note\n"
        "HBB,African,0.01,s,v,,\n"
        f"{row}\n",
    )
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(path)
    message = str(error.value)
    assert "freqs.csv" in message
    assert "line 3" in message
    assert fragment in message
    assert str(tmp_path) not in message


def test_load_carrier_frequencies_invalid_utf8_is_safe(
    tmp_path: Path,
) -> None:
    path = tmp_path / "bad_utf8.csv"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(CarrierFrequencyError) as error:
        load_carrier_frequencies(path)
    assert "bad_utf8.csv" in str(error.value)
    assert "UTF-8" in str(error.value)
    assert str(tmp_path) not in str(error.value)
