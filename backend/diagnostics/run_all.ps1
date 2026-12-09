# Runs the diagnostic on every screenshot given (default: the two reference screenshots).
param([string[]]$Images = @("test_seatmap_2_avec_distinction_affichees.png", "test_seatmap.png"))

$python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
$script = Join-Path $PSScriptRoot "diagnose_seatmap.py"

foreach ($image in $Images) {
    & $python $script $image | Where-Object { $_ -notmatch "Images saved" }
    "====="
}
