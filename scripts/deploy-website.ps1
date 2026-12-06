# Deploy the AFH website to the VPS (https://agentflowharness.com, proxied by Cloudflare).
#
#   powershell -ExecutionPolicy Bypass -File scripts/deploy-website.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/deploy-website.ps1 -PagesOnly
#   powershell -ExecutionPolicy Bypass -File scripts/deploy-website.ps1 -InstallOnly
#
# -PagesOnly is for a change to the site alone: it leaves out downloads/, keeps the files already
# on the VPS, and so uploads a few MB instead of the installers.
#
# -InstallOnly finishes a deploy whose upload went through but whose connection dropped before the
# install: it packs and uploads nothing, and installs the archive that is already on the VPS.
#
# Packs website/ (pages, SDKs, downloads/ with the installer and latest.yml, plus the installer's
# .blockmap from desktop/dist), unpacks it into /var/www/afh, keeps only the current installer,
# and installs deploy/afh-website.nginx as its own nginx site — reloaded only if `nginx -t` passes.
# The first deploy to a new domain also gets its Let's Encrypt certificate (the domain's A record
# must already point at the VPS); if that fails, the running nginx config is left as it was.
# Uses this computer's SSH key for the server in AFH_SERVER or deploy\server.local (user@host).

param([switch]$PagesOnly, [switch]$InstallOnly)

$ErrorActionPreference = "Continue"  # ssh/tar write progress to stderr; exit codes are checked instead
$root = Split-Path -Parent $PSScriptRoot
$serverFile = Join-Path $root "deploy\server.local"
$hostname = if ($env:AFH_SERVER) { $env:AFH_SERVER } elseif (Test-Path $serverFile) { (Get-Content $serverFile -Raw).Trim() } else { throw "Set AFH_SERVER, or put user@host in deploy\server.local" }
$ssh = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=30")

# The connection to the VPS drops now and then, often right after a long upload. A step that only
# copies a file is safe to repeat; the install is repeated only when ssh itself could not connect (255).
function Invoke-Step([string]$what, [scriptblock]$step, [switch]$OnlyIfNoConnection) {
  for ($n = 1; $n -le 8; $n++) {
    & $step
    if ($LASTEXITCODE -eq 0) { return }
    if ($OnlyIfNoConnection -and $LASTEXITCODE -ne 255) { break }
    Write-Host "    ${what}: no connection (try $n of 8), waiting"
    Start-Sleep -Seconds 20
  }
  throw "$what failed"
}
$site = "/var/www/afh"
$domain = "agentflowharness.com"

$website = Join-Path $root "website"
$downloads = Join-Path $website "downloads"
$installer = Get-ChildItem $downloads -Filter "AFH-Setup-*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $installer) { throw "No installer in website/downloads - build a release first" }
$map = Join-Path $root ("desktop\dist\" + $installer.Name + ".blockmap")
if (Test-Path $map) { Copy-Item $map $downloads -Force }  # lets the updater fetch only what changed

$tmp = Join-Path $env:TEMP "afh-website.tgz"
if (-not $InstallOnly) {
Write-Host ("==> Packing website ({0}, {1:N0} MB installer)" -f $installer.Name, ($installer.Length / 1MB))
# The pages link styles and scripts under /v/<stamp>/ (nginx serves the same files there), so each
# deploy gets new addresses and nobody sees new pages with yesterday's cached CSS. The rewrite
# happens on a staged copy of the pages; the repo keeps plain /styles.css links.
$stamp = Get-Date -Format "yyyyMMddHHmmss"
$stage = Join-Path $env:TEMP "afh-website-pages"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $stage | Out-Null
foreach ($page in Get-ChildItem $website -Filter "*.html" | Where-Object { -not $_.Name.StartsWith("lab") }) {  # lab*.html: local test pages only
  $html = [IO.File]::ReadAllText($page.FullName)
  $html = $html -replace '(href|src)="/((?:[\w-]+/)*[\w-]+\.(?:css|js))(?:\?v=\w+)?"', ('$1="/v/' + $stamp + '/$2"')
  # module imports (import "/js/page.js", and the imports inside the modules) follow the same stamp
  $html = $html -replace '"imports": \{', ('"imports": {' + "`n      ""/js/"": ""/v/$stamp/js/"",")
  [IO.File]::WriteAllText((Join-Path $stage $page.Name), $html, (New-Object Text.UTF8Encoding $false))
}
# Files for AI agents, built from these pages and this version's code: the pages as Markdown,
# llms.txt, openapi.json and the /.well-known/ discovery files (served from well-known/)
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python (Join-Path $root "scripts\site_agent_files.py") $website $stage | Out-Null
if ($LASTEXITCODE -ne 0) { throw "site_agent_files.py failed" }
$entries = @(Get-ChildItem $website -Name | Where-Object { $_ -ne "README.md" -and -not $_.StartsWith(".") -and -not $_.EndsWith(".html") -and -not ($PagesOnly -and $_ -eq "downloads") })
$pages = @(Get-ChildItem $stage -Name)
# Windows tar: Git's GNU tar reads "C:" as a remote host
& (Join-Path $env:SystemRoot "System32\tar.exe") -czf $tmp -C $website @entries -C $stage @pages
if ($LASTEXITCODE -ne 0) { throw "tar failed" }
Remove-Item $stage -Recurse -Force

Write-Host "==> Uploading"
# The VPS sometimes resets a long upload partway, so the archive goes up with sftp and each retry
# resumes (reput) where the last one stopped. The stale copy from an earlier deploy goes first, or
# reput would append to it.
ssh @ssh $hostname 'rm -f /tmp/afh-website.tgz'
$size = (Get-Item $tmp).Length
$batch = Join-Path $env:TEMP "afh-sftp.txt"
$sent = $false
for ($try = 1; $try -le 8 -and -not $sent; $try++) {
  $verb = if ($try -eq 1) { "put" } else { "reput" }
  [IO.File]::WriteAllText($batch, ("{0} ""{1}"" /tmp/afh-website.tgz`n" -f $verb, ($tmp -replace "\\", "/")), (New-Object Text.UTF8Encoding $false))
  sftp @ssh -o ServerAliveInterval=15 -q -b $batch $hostname | Out-Null
  $got = ssh @ssh $hostname 'stat -c %s /tmp/afh-website.tgz 2>/dev/null || echo 0'
  $sent = ($LASTEXITCODE -eq 0) -and ([int64]$got -eq $size)
  if (-not $sent) { Write-Host ("    connection dropped at {0:N0} of {1:N0} MB, resuming" -f ([int64]$got / 1MB), ($size / 1MB)) }
}
Remove-Item $batch -ErrorAction SilentlyContinue
if (-not $sent) { throw "upload failed" }
} else {
  if (-not (Test-Path $tmp)) { throw "-InstallOnly needs the archive of the last deploy ($tmp)" }
  $script:got = "0"
  Invoke-Step "size check" { $script:got = ssh @ssh $hostname 'stat -c %s /tmp/afh-website.tgz 2>/dev/null || echo 0' }
  if ([int64]$script:got -ne (Get-Item $tmp).Length) { throw "The archive on the VPS is not the whole one: run the deploy without -InstallOnly" }
}
Invoke-Step "nginx file copy" { scp @ssh -q (Join-Path $root "deploy\afh-website.nginx") "${hostname}:/tmp/" }

Write-Host "==> Installing on the VPS"
# A full deploy replaces downloads/ with the local one, but keeps the promo videos uploaded to the server by hand.
$keepDownloads = if ($PagesOnly) { "sudo cp -a $site/downloads $site.new/downloads" } else { "if [ -d $site/downloads/video ]; then sudo mkdir -p $site.new/downloads; sudo rm -rf $site.new/downloads/video; sudo cp -a $site/downloads/video $site.new/downloads/video; fi" }
$remote = @"
set -e
sudo rm -rf $site.new
sudo mkdir -p $site.new
sudo tar -xzf /tmp/afh-website.tgz -C $site.new
$keepDownloads
sudo chown -R www-data:www-data $site.new
sudo find $site.new -type d -exec chmod 755 {} +
sudo find $site.new -type f -exec chmod 644 {} +
if [ -d $site ]; then sudo mv $site $site.old; fi
sudo mv $site.new $site
sudo rm -rf $site.old /tmp/afh-website.tgz
if ! sudo test -f /etc/letsencrypt/live/$domain/fullchain.pem; then
  echo "No certificate for $domain yet - asking Let's Encrypt"
  printf 'server {
  listen 80;
  listen [::]:80;
  server_name $domain www.$domain;
  location ^~ /.well-known/acme-challenge/ { root $site; default_type text/plain; }
  location / { return 404; }
}
' | sudo tee /etc/nginx/sites-enabled/afh-acme >/dev/null
  sudo nginx -t && sudo systemctl reload nginx
  got=yes
  if ! sudo certbot certonly --webroot -w $site -d $domain -d www.$domain --non-interactive --keep-until-expiring; then
    echo "(no certificate for www.$domain - trying $domain alone)"
    sudo certbot certonly --webroot -w $site -d $domain --non-interactive --keep-until-expiring || got=no
  fi
  sudo rm -f /etc/nginx/sites-enabled/afh-acme
  sudo systemctl reload nginx
  if [ "`$got" = no ]; then
    echo "Could not get a certificate for ${domain}: does its A record point at this server? The site config was not changed." >&2
    exit 1
  fi
fi
sudo install -m 644 /tmp/afh-website.nginx /etc/nginx/sites-available/afh-website
rm -f /tmp/afh-website.nginx
sudo ln -sf /etc/nginx/sites-available/afh-website /etc/nginx/sites-enabled/afh-website
if sudo nginx -t 2>/tmp/afh-nginx-test; then
  sudo systemctl reload nginx
  echo "nginx reloaded"
else
  cat /tmp/afh-nginx-test
  sudo rm -f /etc/nginx/sites-enabled/afh-website
  echo "nginx config test failed - site disabled, other sites untouched" >&2
  exit 1
fi
ls -la $site/downloads
"@
# Sent as a file, not piped: PowerShell's pipe would prepend a byte-order mark and CR line ends.
$script = Join-Path $env:TEMP "afh-install.sh"
[IO.File]::WriteAllText($script, ($remote -replace "`r", ""), (New-Object Text.UTF8Encoding $false))
Invoke-Step "install script copy" { scp @ssh -q $script "${hostname}:/tmp/afh-install.sh" }
Invoke-Step "remote install" { ssh @ssh $hostname 'bash /tmp/afh-install.sh; s=$?; rm -f /tmp/afh-install.sh; exit $s' } -OnlyIfNoConnection
Remove-Item $script -ErrorAction SilentlyContinue
Remove-Item $tmp -ErrorAction SilentlyContinue
Write-Host "Done: https://$domain" -ForegroundColor Green
