# nuke.ps1 - the Windows launcher, run by nuke.cmd. It finds a working Python for nuke.py,
# falls back to a PowerShell stop when none works, and after a stop checks the result through
# a second path. Windows PowerShell 5.1 or later; no modules. Its own flags:
#   --fallback      use the PowerShell stop even when Python works
#   --no-verify     skip the independent check after a stop
#   --python PATH   try this interpreter first (also $env:NUKE_PYTHON)
# Not yet run on Windows: built and checked on macOS only.

$ErrorActionPreference = 'Continue'
$Version = '1.2.0'
$NukeDir = $PSScriptRoot
$Limit = 'the PowerShell stop does not watch for spawned children, outside connections, file writes or persistence changes'

function Say([string]$m) { [Console]::Error.WriteLine("nuke: $m") }

# ---------------------------------------------------------------- launcher flags

$force = $false; $noVerify = $false; $pyArg = $null; $rest = @()
for ($i = 0; $i -lt $args.Count; $i++) {
    $a = [string]$args[$i]
    if ($a -eq '--fallback') { $force = $true }
    elseif ($a -eq '--no-verify') { $noVerify = $true }
    elseif ($a -eq '--python') {
        if ($i + 1 -ge $args.Count) { Say '--python needs a path'; exit 2 }
        $i++; $pyArg = [string]$args[$i]
    }
    elseif ($a -like '--python=*') { $pyArg = $a.Substring(9) }
    else { $rest += $a }
}

# ---------------------------------------------------------------- install check

$modified = @()
$manifest = Join-Path $NukeDir 'MANIFEST'
if (Test-Path -LiteralPath $manifest) {
    foreach ($line in Get-Content -LiteralPath $manifest) {
        $parts = $line -split '\s+', 2
        if ($parts.Count -ne 2 -or $parts[0].Length -ne 64) { continue }
        $file = Join-Path $NukeDir $parts[1].Trim()
        $got = $null
        try { $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLower() } catch { }
        if ($got -ne $parts[0].ToLower()) { $modified += $parts[1].Trim() }
    }
    if ($modified.Count) { Say "installed files changed since install: $($modified -join ', ') (run install.ps1 to repair)" }
}

# ---------------------------------------------------------------- Python discovery

function Test-Python([string]$exe, [string[]]$pre) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $false }
    if ($exe -like '*\WindowsApps\*') { return $false }   # a Store alias opens the Store instead of running
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = (@($pre) + @('-I', '-c', '"import sys; sys.exit(0 if sys.version_info >= (3, 9) else 3)"')) -join ' '
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    try { $p = [System.Diagnostics.Process]::Start($psi) } catch { return $false }
    if (-not $p.WaitForExit(5000)) { try { $p.Kill() } catch { }; return $false }
    return ($p.ExitCode -eq 0)
}

$script:tried = 0
function Find-Python {
    $cands = @()
    foreach ($c in @($pyArg, $env:NUKE_PYTHON)) { if ($c) { $cands += , @($c, @()) } }
    $py = Join-Path $env:SystemRoot 'py.exe'
    if (Test-Path -LiteralPath $py) { $cands += , @($py, @('-3')) }
    if ($env:LOCALAPPDATA) {
        Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending | ForEach-Object { $cands += , @((Join-Path $_.FullName 'python.exe'), @()) }
    }
    if ($env:APPDATA) {
        Get-ChildItem -Path (Join-Path $env:APPDATA 'uv\python') -Directory -Filter 'cpython-3*' -ErrorAction SilentlyContinue |
            ForEach-Object { $cands += , @((Join-Path $_.FullName 'python.exe'), @()) }
    }
    foreach ($name in 'python', 'python3') {
        Get-Command $name -CommandType Application -ErrorAction SilentlyContinue |
            ForEach-Object { $cands += , @($_.Source, @()) }
    }
    foreach ($c in $cands) {
        $script:tried++
        if (Test-Python $c[0] $c[1]) { return , $c }
        if ($c[0] -eq $pyArg) { Say "--python $pyArg did not pass its check; trying others" }
    }
    return $null
}

# ---------------------------------------------------------------- PowerShell stop

function Read-Fallback {
    $tsv = Join-Path $NukeDir 'fallback.tsv'
    $cat = @{ interp = @{}; prefixes = @(); entries = [ordered]@{} }
    foreach ($line in Get-Content -LiteralPath $tsv -ErrorAction Stop) {
        if ($line -like '#*' -or -not $line) { continue }
        $f = $line -split "`t"
        if ($f.Count -lt 4) { continue }
        if ($f[0] -eq 'interp') { $cat.interp[$f[2].ToLower()] = $true; continue }
        if ($f[0] -eq 'interp_prefix') { $cat.prefixes += $f[2].ToLower(); continue }
        if (-not $cat.entries.Contains($f[1])) {
            $cat.entries[$f[1]] = @{ kind = $f[3]; exe = @(); prefix = @(); suffix = @(); args = @() }
        }
        $e = $cat.entries[$f[1]]
        switch ($f[0]) {
            'exe' { $e.exe += $f[2].ToLower() }
            'prefix' { $e.prefix += $f[2].ToLower() }
            'suffix' { $e.suffix += $f[2].ToLower() }
            'args' { $e.args += $f[2].ToLower() }
        }
    }
    return $cat
}

function Get-BaseName([string]$p) {
    if (-not $p) { return '' }
    $n = ($p.Trim('"') -split '[\\/]')[-1].ToLower()
    if ($n.EndsWith('.exe')) { $n = $n.Substring(0, $n.Length - 4) }
    return $n
}

function Test-Bounded([string]$needle, [string]$text) {
    $n = $needle.ToLower(); $t = $text.ToLower(); $b = '/\@._-'
    $s = $t.IndexOf($n)
    while ($s -ge 0) {
        $e = $s + $n.Length
        $left = ($s -eq 0) -or $b.Contains($t[$s - 1]) -or $b.Contains($n[0])
        $right = ($e -ge $t.Length) -or $b.Contains($t[$e]) -or $b.Contains($n[$n.Length - 1])
        if ($left -and $right) { return $true }
        $s = $t.IndexOf($n, $s + 1)
    }
    return $false
}

function Get-Match($proc, $cat) {
    $names = @((Get-BaseName $proc.Exe), (Get-BaseName $proc.Argv0)) | Where-Object { $_ }
    $interp = $false
    foreach ($n in $names) {
        if ($cat.interp.ContainsKey($n)) { $interp = $true }
        foreach ($x in $cat.prefixes) { if ($n.StartsWith($x)) { $interp = $true } }
    }
    $tokens = @()
    if ($interp) {
        $words = @($proc.Args -split '\s+' | Where-Object { $_ } | ForEach-Object { $_.Trim('"') })
        for ($k = 1; $k -lt $words.Count -and $tokens.Count -lt 1; $k++) {
            if ($words[$k] -eq '-m' -and $k + 1 -lt $words.Count) { $tokens += $words[$k + 1]; break }
            if ($words[$k] -in '-c', '-e', '--eval') { break }
            if (-not $words[$k].StartsWith('-')) { $tokens += $words[$k] }
        }
    }
    foreach ($name in $cat.entries.Keys) {
        $e = $cat.entries[$name]
        foreach ($n in $names) {
            if ($e.exe -contains $n) { return @($name, $e.kind, "executable $n") }
            foreach ($x in $e.prefix) { if ($n.StartsWith($x)) { return @($name, $e.kind, "executable $n") } }
            foreach ($x in $e.suffix) { if ($n.EndsWith($x)) { return @($name, $e.kind, "executable $n") } }
        }
        foreach ($a in $e.args) { foreach ($t in $tokens) { if (Test-Bounded $a $t) { return @($name, $e.kind, "interpreter running $a") } } }
    }
    return $null
}

function Get-Table {
    $rows = @{}
    try { $cim = Get-CimInstance Win32_Process -ErrorAction Stop } catch { return $null }
    foreach ($p in $cim) {
        $argv0 = ''
        if ($p.CommandLine) {
            if ($p.CommandLine.StartsWith('"')) { $argv0 = $p.CommandLine.Substring(1).Split('"')[0] }
            else { $argv0 = ($p.CommandLine -split '\s+')[0] }
        }
        $rows[[int]$p.ProcessId] = [pscustomobject]@{
            Pid = [int]$p.ProcessId; Ppid = [int]$p.ParentProcessId; Exe = [string]$p.ExecutablePath
            Args = [string]$p.CommandLine; Argv0 = $argv0; Start = $p.CreationDate
        }
    }
    foreach ($r in $rows.Values) {   # a parent that started after its child is a reused pid
        $parent = $rows[$r.Ppid]
        if ($parent -and $parent.Start -and $r.Start -and $parent.Start -gt $r.Start) { $r.Ppid = 0 }
    }
    return $rows
}

function Get-Subtree($rows, [int]$root) {
    $seen = @{}; $stack = New-Object System.Collections.Stack; $stack.Push($root)
    while ($stack.Count) {
        $p = $stack.Pop()
        if ($seen.ContainsKey($p)) { continue }
        $seen[$p] = $true
        foreach ($r in $rows.Values) { if ($r.Ppid -eq $p -and $r.Pid -ne $p) { $stack.Push($r.Pid) } }
    }
    return $seen.Keys
}

function Invoke-Scan($o) {
    $cat = Read-Fallback
    $rows = Get-Table
    if ($null -eq $rows) { Say 'could not read the process table (Get-CimInstance failed); nothing was signaled'; exit 4 }
    $mine = Get-Subtree $rows $PID
    $chain = @(); $p = $PID; $seen = @{}
    while ($rows.ContainsKey($p) -and $rows[$p].Ppid -gt 0 -and -not $seen.ContainsKey($p)) {
        $seen[$p] = $true; $p = $rows[$p].Ppid; $chain += $p
    }
    $hit = @{}
    foreach ($r in $rows.Values) {
        if ($mine -contains $r.Pid -or $r.Pid -le 4) { continue }
        $m = Get-Match $r $cat
        if ($m) { $hit[$r.Pid] = $m }
    }
    # a plain hashtable: an [ordered] dictionary indexed by an int pid would index by position
    $roots = @{}
    foreach ($pid0 in ($hit.Keys | Sort-Object)) {
        $p = $pid0; $isRoot = $true; $up = @{}
        while ($rows.ContainsKey($p) -and $rows[$p].Ppid -gt 0 -and -not $up.ContainsKey($p)) {
            $up[$p] = $true; $p = $rows[$p].Ppid
            if ($hit.ContainsKey($p)) { $isRoot = $false; break }
        }
        if ($isRoot) { $roots[$pid0] = $hit[$pid0] }
    }
    $names = @($cat.entries.Keys | ForEach-Object { $_.ToLower() })
    function Resolve-Sel([string[]]$sel) {
        $out = @()
        foreach ($tok in ($sel -join ' ') -split '[,\s]+') {
            if (-not $tok) { continue }
            if ($tok -match '^\d+$') { $out += [int]$tok; continue }
            if ($names -notcontains $tok.ToLower()) { Say "``$tok`` is not a process id or a catalog name"; exit 2 }
            foreach ($k in @($roots.Keys)) { if ($roots[$k][0] -eq $tok.ToLower()) { $out += $k } }
        }
        return , $out   # the comma keeps an empty result an empty array instead of $null
    }
    $spared = @{}
    foreach ($s in (Resolve-Sel $o.Spare)) { foreach ($q in (Get-Subtree $rows $s)) { $spared[$q] = $true } }
    if ($o.SpareCaller) {
        $far = $null; foreach ($c in $chain) { if ($roots.ContainsKey($c)) { $far = $c } }
        if ($far) { foreach ($q in (Get-Subtree $rows $far)) { $spared[$q] = $true } }
    }
    # with a selection, only what it names is a target: one that matches nothing stops nothing
    $haveOnly = [bool]$o.Only.Count
    $only = @()
    if ($haveOnly) { $only = @(Resolve-Sel $o.Only) }
    $result = [pscustomobject]@{ Roots = @(); Targets = @(); Callers = @(); Spared = @(); Starts = @{} }
    foreach ($k in ($roots.Keys | Sort-Object)) {
        $name = $roots[$k][0]
        if ($spared.ContainsKey($k) -or ($haveOnly -and $only -notcontains $k)) {
            $result.Spared += [pscustomobject]@{ pid = $k; name = $name }
            foreach ($q in (Get-Subtree $rows $k)) { $spared[$q] = $true }
            continue
        }
        $state = if ($chain -contains $k) { 'caller' } else { 'target' }
        $result.Roots += [pscustomobject]@{ pid = $k; name = $name; kind = $roots[$k][1]; state = $state; why = $roots[$k][2] }
        foreach ($q in (Get-Subtree $rows $k | Sort-Object)) {
            if ($spared.ContainsKey($q) -or $mine -contains $q) { continue }
            $kind = if ($q -eq $k) { $roots[$k][1] } else { 'child' }
            $result.Targets += [pscustomobject]@{ pid = $q; name = $name; kind = $kind; result = 'pending' }
            $result.Starts[$q] = $rows[$q].Start
            if ($chain -contains $q) { $result.Callers += $q }
        }
    }
    return $result
}

function Get-Options([string[]]$argv) {
    $o = [pscustomobject]@{ Cmd = ''; Only = @(); Spare = @(); Sel = @(); Dry = $false; Json = $false; Freeze = $false
        Grace = 3.0; SpareCaller = $false; IncludeCaller = $false; CustomCatalog = $false }
    for ($i = 0; $i -lt $argv.Count; $i++) {
        $a = $argv[$i]
        switch -Wildcard ($a) {
            '--spare' { $i++; $o.Spare += $argv[$i] }
            '--spare=*' { $o.Spare += $a.Substring(8) }
            '--grace' { $i++; $o.Grace = [double]$argv[$i] }
            '--grace=*' { $o.Grace = [double]$a.Substring(8) }
            '--dry-run' { $o.Dry = $true }
            '--json' { $o.Json = $true }
            '--freeze' { $o.Freeze = $true }
            '--spare-caller' { $o.SpareCaller = $true }
            '--include-caller' { $o.IncludeCaller = $true }
            '--catalog' { $i++; $o.CustomCatalog = $true }
            '--catalog=*' { $o.CustomCatalog = $true }
            default {
                if ($a.StartsWith('-')) { $o.Sel += $a }   # checked by the caller
                elseif (-not $o.Cmd) { $o.Cmd = $a }
                else { $o.Only += $a }
            }
        }
    }
    if (-not $o.Cmd) { $o.Cmd = 'all' }
    if ($o.Cmd -eq 'except') { $o.Spare += $o.Only; $o.Only = @() }
    return $o
}

function Test-Alive([int]$p) { return [bool](Get-Process -Id $p -ErrorAction SilentlyContinue) }

function Get-Planned([int]$id, $starts) {
    # the process with this pid, only while it is still the one the scan planned: Windows reuses
    # pids quickly, so a pid freed during the grace period can name another program by the end
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if (-not $p) { return $null }
    $want = $starts[$id]
    if ($want) {
        try { if ([Math]::Abs(($p.StartTime - $want).TotalSeconds) -gt 1) { return $null } } catch { return $null }
    }
    return $p
}

function Stop-Planned([int]$id, $starts) {
    $p = Get-Planned $id $starts
    if ($p) { try { $p.Kill() } catch { } }
}

function Invoke-FallbackStop([string[]]$argv) {
    $o = Get-Options $argv
    foreach ($flag in $o.Sel) {
        if ($flag -in '-h', '--help') { $o.Cmd = 'help'; continue }
        if ($flag -eq '--version') { "nuke $Version (PowerShell fallback)"; exit 0 }
        if ($flag -in '--no-input', '--no-unload', '--no-file-scan', '--debug') { continue }
        if ($flag -in '--model-files') { Say "$flag needs nuke.py, which could not run"; exit 2 }
        Say "unknown flag $flag (see nuke --help)"; exit 2
    }
    if ($o.CustomCatalog) { Say '--catalog needs nuke.py, which could not run; the PowerShell stop reads only fallback.tsv'; exit 2 }
    if ($o.Grace -lt 0 -or $o.Grace -gt 60) { Say '--grace must be between 0 and 60 seconds'; exit 2 }
    if ($o.Cmd -notin 'all', 'list', 'only', 'except', 'verify', 'help', 'doctor') { Say "unknown command $($o.Cmd)"; exit 2 }
    # a missing or blank selection would select nothing and read as "everything"
    $named = @($o.Only + $o.Spare | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ })
    if ($o.Cmd -in 'only', 'except' -and -not $named.Count) { Say "``nuke $($o.Cmd)`` needs at least one process id or name"; exit 2 }
    if ($o.Cmd -eq 'help') {
        "usage: nuke [all|list|only|except|verify|help] [SEL...] [--spare SEL] [--spare-caller] [--include-caller] [--grace SECONDS] [--dry-run] [--json]"
        ""
        "nuke - stop every AI process on this machine at once (PowerShell fallback, version $Version)."
        "Used when no working Python was found. It matches programs from fallback.tsv, asks each to close, waits"
        "the grace period, then ends it. $Limit."
        ""
        "exit codes: 0 all stopped (verify: nothing running); 1 something survived (verify: something is"
        "running); 2 usage error; 4 the process table or name list could not be read."
        exit 0
    }
    if ($o.Cmd -eq 'doctor') { Say 'doctor needs nuke.py, which could not run'; exit 2 }
    if ($o.Cmd -eq 'verify') { $o.SpareCaller = $true }
    $scan = Invoke-Scan $o
    if ($o.Cmd -in 'list', 'verify') {
        $shown = if ($o.Cmd -eq 'verify') { @($scan.Roots | Where-Object { $_.state -eq 'target' }) } else { @($scan.Roots) }
        if ($o.Json) {
            $key = if ($o.Cmd -eq 'verify') { 'running' } else { 'processes' }
            [ordered]@{ version = $Version; runner = 'powershell'; $key = @($shown) } | ConvertTo-Json -Depth 4
        } elseif ($shown.Count) { $shown | Format-Table pid, name, kind, state, why -AutoSize | Out-String }
        else { if ($o.Cmd -eq 'verify') { 'verify: no AI processes running.' } else { 'No AI processes found.' } }
        if ($o.Cmd -eq 'verify' -and $shown.Count) { exit 1 }
        exit 0
    }
    if ($scan.Callers.Count -and -not $o.IncludeCaller -and [Console]::IsInputRedirected) {
        Say 'this would stop the session that ran nuke, and there is no terminal to confirm it; add --spare-caller to keep it up or --include-caller to stop it too'
        exit 2
    }
    if ($o.Dry) {
        if ($o.Json) { [ordered]@{ version = $Version; runner = 'powershell'; dry_run = $true; targets = @($scan.Targets); spared = @($scan.Spared) } | ConvertTo-Json -Depth 4 }
        else { "dry run (PowerShell stop): would stop $($scan.Targets.Count) processes; signal nothing."; $scan.Targets | Format-Table pid, name, kind -AutoSize | Out-String }
        exit 0
    }
    $work = @($scan.Targets | Where-Object { $scan.Callers -notcontains $_.pid })
    Say "stopping $($work.Count) processes with the PowerShell stop (close, $($o.Grace)s grace, end); $Limit"
    if ($o.Freeze) { Say '--freeze is not available in the PowerShell stop; ending at once instead'; $o.Grace = 0 }
    foreach ($t in $work) {
        $p = Get-Planned $t.pid $scan.Starts
        if ($p) { try { [void]$p.CloseMainWindow() } catch { } }
    }
    $deadline = (Get-Date).AddSeconds($o.Grace)
    while ((Get-Date) -lt $deadline -and @($work | Where-Object { Get-Planned $_.pid $scan.Starts }).Count) { Start-Sleep -Milliseconds 200 }
    foreach ($t in $work) { Stop-Planned $t.pid $scan.Starts }
    Start-Sleep -Milliseconds 500
    $again = Invoke-Scan $o
    $respawned = @()
    foreach ($t in $again.Targets) {
        if ($again.Callers -contains $t.pid) { continue }
        Stop-Planned $t.pid $again.Starts
        if (@($work | ForEach-Object { $_.pid }) -notcontains $t.pid) { $respawned += $t }
    }
    $code = 0
    foreach ($t in $scan.Targets) {
        if ($scan.Callers -contains $t.pid) { $t.result = 'stops-last' }
        elseif (Get-Planned $t.pid $scan.Starts) { $t.result = 'survived'; $code = 1 }
        else { $t.result = 'stopped' }
    }
    if ($respawned.Count -and $code -eq 0) { $code = 3 }
    $mode = if ($o.Freeze) { 'freeze' } else { 'terminate' }
    if ($o.Json) {
        [ordered]@{ version = $Version; runner = 'powershell'; mode = $mode; exit = $code; targets = @($scan.Targets)
            spared = @($scan.Spared); not_permitted = @(); respawned = @($respawned); unchecked = @(); limits = @($Limit)
            caller_terminated_last = @($scan.Callers) } | ConvertTo-Json -Depth 4
    } else {
        $n = @($scan.Targets | Where-Object { $_.result -eq 'stopped' }).Count
        "$mode (PowerShell stop): $n of $($scan.Targets.Count) processes stopped."
        foreach ($t in $scan.Targets | Where-Object { $_.result -eq 'survived' }) { "  SURVIVED  $($t.pid)  $($t.name)" }
        foreach ($t in $respawned) { "  RESPAWNED  $($t.pid)  $($t.name)  (ended again)" }
        "  NOT CHECKED HERE  $Limit"
    }
    foreach ($c in $scan.Callers) { Stop-Planned $c $scan.Starts }
    exit $code
}

# ---------------------------------------------------------------- main

$usePython = -not $force
if ($modified -contains 'nuke.py' -or $modified -contains 'catalog.json') { $usePython = $false; Say 'not running a changed nuke.py or catalog.json' }
if (-not (Test-Path -LiteralPath (Join-Path $NukeDir 'nuke.py'))) { $usePython = $false }

if ($usePython) {
    $found = Find-Python
    if ($found) {
        & $found[0] @($found[1]) -I (Join-Path $NukeDir 'nuke.py') @rest
        $rc = $LASTEXITCODE
        if ($rc -notin 0, 1, 2, 3, 130) {
            Say "nuke.py could not finish (exit $rc); running the PowerShell stop"
            Invoke-FallbackStop $rest
        }
        $o = Get-Options $rest
        if (-not $noVerify -and $rc -in 0, 1, 3 -and $o.Cmd -in 'all', 'only', 'except' -and -not $o.Dry `
                -and -not $o.CustomCatalog -and -not $o.IncludeCaller) {
            $o.SpareCaller = $true
            $left = @((Invoke-Scan $o).Roots | Where-Object { $_.state -eq 'target' })
            if ($left.Count) {
                Say ("independent check: still running after the stop: " + (($left | ForEach-Object { "$($_.name)($($_.pid))" }) -join ' '))
                if ($rc -in 0, 3) { $rc = 1 }
            }
        }
        exit $rc
    }
    Say "no working Python 3.9+ found (tried $script:tried); running the PowerShell stop"
}
Invoke-FallbackStop $rest
