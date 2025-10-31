param(
  [string]$BucketName,
  [string]$FolderPath = "web"
)

if(-not $BucketName){
  Write-Host "Usage: .\\scripts\\deploy_frontend.ps1 -BucketName <web-bucket-name> [-FolderPath web]" -ForegroundColor Yellow
  exit 1
}
if(-not (Test-Path $FolderPath)){
  Write-Error "Folder '$FolderPath' not found"
  exit 1
}

Write-Host "Uploading contents of '$FolderPath' to 's3://$BucketName/' via yc CLI..." -ForegroundColor Cyan

# Ensure yc CLI is installed and authenticated (yc init)
$yc = Get-Command yc -ErrorAction SilentlyContinue
if(-not $yc){
  Write-Error "yc CLI not found. Install https://cloud.yandex.com/en/docs/cli/quickstart"
  exit 1
}

# Create bucket if it doesn't exist (Terraform should manage it, but keep this idempotent)
try{
  $exists = (yc storage bucket get --name $BucketName) 2>$null
} catch {
  $exists = $null
}
if(-not $exists){
  Write-Host "Bucket not found, creating..." -ForegroundColor Yellow
  yc storage bucket create --name $BucketName --default-storage-class STANDARD | Out-Null
  yc storage bucket update --name $BucketName --anonymous-access read | Out-Null
}

# Upload recursively
$rc = yc storage cp --recursive "$FolderPath/*" "s3://$BucketName/" 2>&1
if($LASTEXITCODE -ne 0){
  Write-Error "Upload failed: $rc"
  exit 1
}

$siteUrl = "https://$BucketName.website.yandexcloud.net"
Write-Host "Deployed. Website: $siteUrl" -ForegroundColor Green
