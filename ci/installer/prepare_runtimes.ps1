# Offline inputs only. Run before ISCC; never downloads or installs anything.
param([string]$RuntimeDir = (Join-Path $PSScriptRoot 'runtimes'))
$ErrorActionPreference = 'Stop'
try {
  # Do not allow a stale include to survive a failed verification.
  $include = Join-Path $PSScriptRoot 'runtime_hashes.iss'
  if (Test-Path $include) { Remove-Item -LiteralPath $include -Force }
  $entries = @(
    @{ File = 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe'; Define = 'WebViewSHA256'; Architecture = 'x64'; Source = 'https://developer.microsoft.com/microsoft-edge/webview2/' },
    @{ File = 'ndp48-x86-x64-allos-enu.exe'; Define = 'DotNetSHA256'; Architecture = 'x86/x64'; Source = 'https://dotnet.microsoft.com/download/dotnet-framework/net48' }
  )
  $defines = @()
  $manifest = @()
  foreach ($entry in $entries) {
    $file = Join-Path $RuntimeDir $entry.File
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing offline runtime: $file" }
    $signature = Get-AuthenticodeSignature -LiteralPath $file
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') {
      throw "Invalid Microsoft signature: $file"
    }
    $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    $info = (Get-Item -LiteralPath $file).VersionInfo
    $defines += ('#define ' + $entry.Define + ' "' + $hash + '"')
    $manifest += [ordered]@{ file = $entry.File; sha256 = $hash; product_version = $info.ProductVersion; intended_architecture = $entry.Architecture; official_download_page = $entry.Source; signer = $signature.SignerCertificate.Subject; verified_utc = [DateTime]::UtcNow.ToString('o') }
  }
  # Caller must stage these exact files in installer/runtimes before compilation.
  if ((Resolve-Path $RuntimeDir).Path -ne (Join-Path $PSScriptRoot 'runtimes')) { throw 'RuntimeDir must be installer/runtimes' }
  $manifest | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $PSScriptRoot 'runtime_manifest.json') -Encoding UTF8
  $defines | Set-Content $include -Encoding ASCII
  exit 0
} catch {
  Write-Error $_ -ErrorAction Continue
  exit 1
}
