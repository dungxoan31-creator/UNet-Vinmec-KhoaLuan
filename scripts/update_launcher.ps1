param([Parameter(Mandatory)][string]$Repository)

$env:GIT_TERMINAL_PROMPT = "0"
$env:GCM_INTERACTIVE = "Never"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[CAP NHAT] Git khong kha dung."
    exit 0
}

$branch = git -C $Repository symbolic-ref --quiet --short HEAD 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[CAP NHAT] Khong co nhanh dang hoat dong."
    exit 0
}

$changes = git -C $Repository status --porcelain --untracked-files=normal 2>$null
if ($LASTEXITCODE -ne 0 -or $changes) {
    Write-Host "[CAP NHAT] Bo qua vi working tree co thay doi hoac khong doc duoc."
    exit 0
}

$upstream = git -C $Repository rev-parse --symbolic-full-name '@{upstream}' 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[CAP NHAT] Nhanh chua co upstream."
    exit 0
}

$remote = git -C $Repository config --get "branch.$branch.remote"
if ($LASTEXITCODE -ne 0 -or -not $remote) { exit 0 }
if ($remote -ne ".") {
    git -C $Repository fetch --quiet --no-tags -- $remote
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[CAP NHAT] Khong lien lac duoc upstream. Dung phien ban hien tai."
        exit 0
    }
}

$before = git -C $Repository rev-parse HEAD
$target = git -C $Repository rev-parse --verify "$upstream^{commit}"
if ($LASTEXITCODE -ne 0 -or $before -eq $target) {
    Write-Host "[CAP NHAT] Dung phien ban hien tai."
    exit 0
}
git -C $Repository merge-base --is-ancestor $target $before
if ($LASTEXITCODE -eq 0) {
    Write-Host "[CAP NHAT] Nhanh cuc bo da chua upstream."
    exit 0
}
git -C $Repository merge-base --is-ancestor $before $target
if ($LASTEXITCODE -ne 0) {
    Write-Host "[CAP NHAT] Hai nhanh da phan ky. Dung phien ban hien tai."
    exit 0
}
$changes = git -C $Repository status --porcelain --untracked-files=normal
$currentBranch = git -C $Repository symbolic-ref --quiet --short HEAD
if ($LASTEXITCODE -ne 0 -or $changes -or $currentBranch -ne $branch) {
    Write-Host "[CAP NHAT] Workspace da thay doi trong luc kiem tra."
    exit 0
}

git -C $Repository -c merge.autostash=false merge --ff-only --quiet $target
if ($LASTEXITCODE -ne 0) {
    Write-Host "[CAP NHAT] Khong the fast-forward. Dung phien ban hien tai."
    exit 0
}
Write-Host "[CAP NHAT] Da cap nhat. Khoi dong lai launcher."
exit 10
