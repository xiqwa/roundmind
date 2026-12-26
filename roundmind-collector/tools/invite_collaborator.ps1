# 邀请协作开发者（模式 A：直接加协作者）
#
# 用法：
#   .\tools\invite_collaborator.ps1 -Username someone
#   .\tools\invite_collaborator.ps1 -Username someone -Permission pull
#
# 权限级别：pull（只读）/ triage（只读+管 issue）/ push（可推分支，推荐）/ maintain / admin（不要给）
# 需要 gh CLI 已登录且对仓库有 admin 权限。conversation 会收到邀请，对方接受后生效。

param(
    [Parameter(Mandatory = $true)][string]$Username,
    [ValidateSet('pull', 'triage', 'push', 'maintain')][string]$Permission = 'push',
    [string]$Repo = 'xiqwa/roundmind-collector'
)

$ErrorActionPreference = 'Stop'

if ($Username -notmatch '^[A-Za-z0-9][A-Za-z0-9-]{0,38}$') {
    throw "用户名格式不对：$Username"
}

Write-Output "邀请 $Username 到 $Repo（权限 $Permission）…"
gh api -X PUT "repos/$Repo/collaborators/$Username" -f permission=$Permission | Out-Null
if ($LASTEXITCODE -ne 0) { throw "邀请失败，检查 gh 登录状态与用户名" }

$state = gh api "repos/$Repo/invitations" --jq ".[] | select(.invitee.login==`"$Username`") | .invitee.login + ' 待接受'" 2>$null
Write-Output ("已发送邀请。" + $(if ($state) { "状态：$state" } else { "" }))
Write-Output "对方接受后，让他执行："
Write-Output "  git clone https://github.com/$Repo.git"
Write-Output "  cd roundmind-collector"
Write-Output "  # 先读 CONTRIBUTING.md，再开分支开发"
Write-Output ""
Write-Output "提醒：私有仓库免费计划不支持分支保护，main 只接受 PR 是约定。"
Write-Output "撤销权限：gh api -X DELETE repos/$Repo/collaborators/$Username"
