Set-Location -LiteralPath $PSScriptRoot
$py = Join-Path $PSScriptRoot "venv\Scripts\python.exe"
$langkah = @(
  @("pytest", "-m", "pytest"),
  @("rekam_verifikasi", "-m", "scripts.rekam_verifikasi"),
  @("run_eval", "-m", "evaluation.run_eval"),
  @("validasi_sitasi", "-m", "evaluation.validasi_sitasi"),
  @("faithfulness_per_jenis", "-m", "evaluation.faithfulness_per_jenis"),
  @("faithfulness_terarah", "-m", "evaluation.faithfulness_terarah"),
  @("analisis_statistik", "-m", "evaluation.analisis_statistik")
)
foreach ($l in $langkah) {
  Write-Host "`n=== $($l[0]) ===" -ForegroundColor Cyan
  & $py $l[1] $l[2]
  if ($LASTEXITCODE -ne 0) { Write-Host "BERHENTI: $($l[0]) gagal" -ForegroundColor Red; exit 1 }
}
Write-Host "`nSELESAI SEMUA" -ForegroundColor Green
