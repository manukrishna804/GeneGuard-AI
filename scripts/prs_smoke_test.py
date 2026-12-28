"""
End-to-end PRS smoke test (no mocks, no external tools).

Run from PowerShell:
    python scripts\\prs_smoke_test.py

The script:
  1. Creates a temporary folder with a tiny GRCh38 .vcf.gz and a 5-row
     PGS-style scoring file.
  2. Registers the scoring file as a temporary in-memory PRS model and
     runs run_prs_pipeline() on the generated files.
  3. Prints the expected vs actual raw PRS and checks the expected result.
  4. Prints exact PowerShell 7 commands to start the API with the same
     temporary registry entry and POST the VCF to /api/v1/prs/calculate.

Expected raw PRS (hand calculation)
-----------------------------------
Model/scoring rows:

  1. rsALIGNED  chr1:100  effect=G other=A beta=2.0
     VCF: REF=A ALT=G GT=0/1
     Alignment: ALIGNED (ALT is effect allele)
     ALT dosage = 1 (one G allele)
     Contribution = 1 * 2.0 = 2.0

  2. rsREVERSED chr1:200  effect=A other=G beta=3.0
     VCF: REF=A ALT=G GT=0/0
     Alignment: REVERSED (REF is effect allele)
     ALT dosage = 0 -> effect dosage = 2 - 0 = 2
     Contribution = 2 * 3.0 = 6.0

  3. rsMISSING  chr1:300  effect=T other=C beta=5.0
     VCF: REF=C ALT=T GT=./.
     Missing GT -> excluded_missing_gt=1, contribution = 0

  4. rsAMBIG    chr1:400  effect=A other=T beta=4.0
     VCF: REF=T ALT=A GT=0/1
     A/T pair is strand-ambiguous -> excluded_ambiguous=1,
     contribution = 0

  5. rsABSENT   chr1:500  effect=G other=A beta=7.0
     No record at chr1:500 in the VCF -> NOT_FOUND, contribution = 0

Expected raw PRS = 2.0 + 6.0 = 8.0
Expected excluded counts: ambiguous=1, missing_gt=1
"""

import gzip
import os
import socket
import sys
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.chdir(BACKEND_DIR)

from app.modules.wes_analysis.prs.model_cache import clear_model_cache
from app.modules.wes_analysis.prs.model_registry import PRS_MODELS
from app.modules.wes_analysis.prs.prs_pipeline import run_prs_pipeline


SMOKE_DISEASE = "Smoke Test Disease"
SMOKE_SAMPLE_ID = "SMOKE_SAMPLE_1"
EXPECTED_RAW_PRS = 8.0


def write_smoke_vcf(vcf_path: Path) -> None:
    with gzip.open(
        vcf_path,
        "wt",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write("##fileformat=VCFv4.2\n")
        file.write("##reference=GRCh38\n")
        file.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\t"
            f"FORMAT\t{SMOKE_SAMPLE_ID}\n"
        )
        records = [
            "1\t100\trsALIGNED\tA\tG\t.\tPASS\t.\tGT\t0/1",
            "1\t200\trsREVERSED\tA\tG\t.\tPASS\t.\tGT\t0/0",
            "1\t300\trsMISSING\tC\tT\t.\tPASS\t.\tGT\t./.",
            "1\t400\trsAMBIG\tT\tA\t.\tPASS\t.\tGT\t0/1",
        ]
        for record in records:
            file.write(record + "\n")


def write_smoke_scoring_file(pgs_path: Path) -> None:
    pgs_path.write_text(
        "#pgs_id=PGS_SMOKE\n"
        "#pgs_name=PRS Smoke Test Model\n"
        "#genome_build=GRCh38\n"
        "rsID chr_name chr_position effect_allele other_allele "
        "effect_weight\n"
        "rsALIGNED 1 100 G A 2.0\n"
        "rsREVERSED 1 200 A G 3.0\n"
        "rsMISSING 1 300 T C 5.0\n"
        "rsAMBIG 1 400 A T 4.0\n"
        "rsABSENT 1 500 G A 7.0\n",
        encoding="utf-8",
    )


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def write_api_launcher(launcher_path: Path, port: int) -> None:
    launcher_code = f'''\
import os
import sys
from pathlib import Path

BACKEND_DIR = Path({str(BACKEND_DIR)!r})
SMOKE_DIR = Path(__file__).resolve().parent

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

import uvicorn
from app.main import app
from app.modules.wes_analysis.prs.model_cache import clear_model_cache
from app.modules.wes_analysis.prs.model_registry import PRS_MODELS

# Temporary registry entry only: no real PGS model file is required.
PRS_MODELS.clear()
PRS_MODELS["Smoke Test Disease"] = {{
    "pgs_id": "PGS_SMOKE",
    "path": SMOKE_DIR / "smoke_pgs.txt",
    "match_type": "position",
    "published_variant_count": 5,
}}
clear_model_cache()

if __name__ == "__main__":
    port = int(os.environ.get("PRS_SMOKE_PORT", "{port}"))
    uvicorn.run(app, host="127.0.0.1", port=port)
'''
    launcher_path.write_text(launcher_code, encoding="utf-8")


def print_powershell_commands(
    smoke_dir: Path,
    launcher_path: Path,
    port: int,
) -> None:
    env_path = REPO_ROOT / ".env"
    vcf_path = smoke_dir / "smoke.vcf.gz"

    print("\nPowerShell 7 commands - server (run in the repository root):")
    print(
        f'''
$envMap = @{{}}
Get-Content "{env_path}" | ForEach-Object {{
  if ($_ -match '^\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*=(.*)$') {{
    $envMap[$Matches[1]] = $Matches[2].Trim()
  }}
}}
$dbUser = [Uri]::EscapeDataString($envMap['POSTGRES_USER'])
$dbPass = [Uri]::EscapeDataString($envMap['POSTGRES_PASSWORD'])
$env:DATABASE_URL = "postgresql://${{dbUser}}:${{dbPass}}@localhost:5432/geneguard_alembic_fresh"
$uri = [System.Uri]$env:DATABASE_URL
$dbName = $uri.AbsolutePath.TrimStart('/')
Write-Output ("host=" + $uri.Host)
Write-Output ("database=" + $dbName)
if ($uri.Host -ne 'localhost' -or $dbName -ne 'geneguard_alembic_fresh' -or $uri.Port -ne 5432) {{
  throw "Refusing: unexpected DATABASE_URL target"
}}
python "{launcher_path}"
'''.strip()
    )

    print("\nPowerShell 7 commands - POST request (run in a second shell):")
    print(
        f'''
$form = @{{
  patient_id = "SMOKE_PATIENT_001"
  vcf = Get-Item "{vcf_path}"
}}
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:{port}/api/v1/prs/calculate" -Form $form | ConvertTo-Json -Depth 10
'''.strip()
    )


def main() -> int:
    smoke_dir = Path(tempfile.mkdtemp(prefix="geneguard_prs_smoke_"))
    vcf_path = smoke_dir / "smoke.vcf.gz"
    pgs_path = smoke_dir / "smoke_pgs.txt"
    launcher_path = smoke_dir / "run_smoke_api.py"
    api_port = find_free_port()

    write_smoke_vcf(vcf_path)
    write_smoke_scoring_file(pgs_path)
    write_api_launcher(launcher_path, api_port)

    # Temporary registry entry for this Python process only.
    PRS_MODELS.clear()
    PRS_MODELS[SMOKE_DISEASE] = {
        "pgs_id": "PGS_SMOKE",
        "path": pgs_path,
        "match_type": "position",
        "published_variant_count": 5,
    }
    clear_model_cache()

    result = run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(pgs_path),
        disease=SMOKE_DISEASE,
        sample_id=SMOKE_SAMPLE_ID,
        match_type="position",
    )

    actual_prs = result["prs"]

    print("PRS smoke test temp folder:")
    print(f"  {smoke_dir}")
    print(f"VCF: {vcf_path}")
    print(f"Scoring file: {pgs_path}")
    print(f"Expected raw PRS: {EXPECTED_RAW_PRS}")
    print(f"Actual raw PRS:   {actual_prs}")
    print(f"Score 100:        {result['score_100']}")
    print(f"Score 100 status: {result['score_100_status']}")
    print(f"Score 100 note:   {result['score_100_message']}")
    print(f"Status:           {result['status']}")
    print(f"Build status:     {result['build_status']}")
    print(f"QC:               {result['qc']}")
    print(
        "Exclusions: "
        f"ambiguous={result['excluded_ambiguous']} "
        f"missing_gt={result['excluded_missing_gt']} "
        f"unsupported={result['excluded_unsupported']} "
        f"non_autosomal={result['excluded_non_autosomal']} "
        f"invalid_gt={result['excluded_invalid_gt']}"
    )

    passed = (
        actual_prs is not None
        and abs(actual_prs - EXPECTED_RAW_PRS) < 1e-9
        and result["excluded_ambiguous"] == 1
        and result["excluded_missing_gt"] == 1
        and result["build_status"] == "MATCH"
        and result["score_100"] is None
        and result["score_100_status"] == "NO_VALID_REFERENCE"
        and result["score_100_reference"] is None
    )

    if not passed:
        print("\nRESULT: FAIL")
        print_powershell_commands(smoke_dir, launcher_path, api_port)
        return 1

    print("\nRESULT: PASS - expected and actual raw PRS match.")
    print_powershell_commands(smoke_dir, launcher_path, api_port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
