param(
  [string]$Registry = "cr.yandex/$env:YC_REGISTRY_ID",
  [string]$ApiImageName = "insights-api",
  [string]$WorkerImageName = "insights-worker"
)

# Basic validation and normalization
if ([string]::IsNullOrWhiteSpace($env:YC_REGISTRY_ID)) {
  Write-Error "YC_REGISTRY_ID is not set. Run: yc container registry list, then `$env:YC_REGISTRY_ID='<'registry_id'>'"; exit 1
}

# Normalize registry (remove trailing slashes)
$Registry = ($Registry | ForEach-Object { $_.Trim() }).TrimEnd('/')
if ([string]::IsNullOrWhiteSpace($Registry)) {
  Write-Error "Registry is empty. Example: -Registry cr.yandex/$env:YC_REGISTRY_ID"; exit 1
}

if ([string]::IsNullOrWhiteSpace($ApiImageName)) { $ApiImageName = "insights-api" }
if ([string]::IsNullOrWhiteSpace($WorkerImageName)) { $WorkerImageName = "insights-worker" }

$apiTag    = "$Registry/$ApiImageName:latest"
$workerTag = "$Registry/$WorkerImageName:latest"

function Test-DockerTag($tag) {
  if ([string]::IsNullOrWhiteSpace($tag)) { return $false }
  if ($tag.EndsWith("/")) { return $false }
  if (-not $tag.Contains(":")) { return $false }
  return $true
}

if (-not (Test-DockerTag $apiTag))    { Write-Error "Invalid API image tag: '$apiTag'"; exit 1 }
if (-not (Test-DockerTag $workerTag)) { Write-Error "Invalid Worker image tag: '$workerTag'"; exit 1 }

Write-Host "Using registry: $Registry"
Write-Host "API image tag: $apiTag"
Write-Host "Worker image tag: $workerTag"

Write-Host "Building API image..."
docker build -t $apiTag -f "functions\api\Dockerfile" .
if ($LASTEXITCODE -ne 0) { Write-Error "Docker build API failed"; exit 1 }

Write-Host "Pushing API image..."
docker push $apiTag
if ($LASTEXITCODE -ne 0) { Write-Error "Docker push API failed"; exit 1 }

Write-Host "Building Worker image..."
docker build -t $workerTag -f "functions\worker\Dockerfile" .
if ($LASTEXITCODE -ne 0) { Write-Error "Docker build Worker failed"; exit 1 }

Write-Host "Pushing Worker image..."
docker push $workerTag
if ($LASTEXITCODE -ne 0) { Write-Error "Docker push Worker failed"; exit 1 }

Write-Host "Done. Use these in Terraform: api_image=$apiTag, worker_image=$workerTag"
