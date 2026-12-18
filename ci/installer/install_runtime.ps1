# Called by PrepareToInstall, not a general-purpose installer launcher.
param(
  [Parameter(Mandatory=$true)][ValidateSet('webview2', 'dotnet')][string]$Kind,
  [Parameter(Mandatory=$true)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedHash
)
$ErrorActionPreference = 'Stop'
try {
  if ($Kind -eq 'dotnet') {
    $file = Join-Path $PSScriptRoot 'ndp48-x86-x64-allos-enu.exe'
    $arguments = '/q /norestart /ChainingPackage SPMReport'
  } else {
    $file = Join-Path $PSScriptRoot 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe'
    $arguments = '/silent /install'
  }
  if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $ExpectedHash) { throw 'Runtime hash mismatch' }
  $signature = Get-AuthenticodeSignature -LiteralPath $file
  if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') { throw 'Invalid Microsoft signature' }
  if ($Kind -eq 'dotnet') {
    $process = Start-Process -FilePath $file -ArgumentList $arguments -Verb RunAs -Wait -PassThru
  } else {
    $process = Start-Process -FilePath $file -ArgumentList $arguments -Wait -PassThru
  }
  exit $process.ExitCode
} catch {
  Write-Error $_ -ErrorAction Continue
  exit 1
}
