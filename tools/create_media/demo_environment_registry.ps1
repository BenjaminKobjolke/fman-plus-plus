param(
	[Parameter(Mandatory = $true)]
	[ValidateSet('Set', 'Restore')]
	[string] $Mode,
	[Parameter(Mandatory = $true)]
	[string] $StateFile,
	[string] $FirstFolder,
	[object] $RegistryKey
)

$ErrorActionPreference = 'Stop'
$name = 'FMAN_REFRESH_TEST'
$dotSourced = $MyInvocation.InvocationName -eq '.'
if (-not $RegistryKey) {
	$RegistryKey = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
}

function Send-EnvironmentChange {
	Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class DemoEnvironmentBroadcast {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr SendMessageTimeout(
        IntPtr hwnd, uint msg, UIntPtr wParam, string lParam,
        uint flags, uint timeout, out UIntPtr result);
}
'@
	[UIntPtr] $result = [UIntPtr]::Zero
	[DemoEnvironmentBroadcast]::SendMessageTimeout(
		[IntPtr] 0xffff, 0x001a, [UIntPtr]::Zero,
		'Environment', 0x0002, 5000, [ref] $result
	) | Out-Null
}

function Restore-EnvironmentValue($state, $targetKey = $RegistryKey, $valueName = $name) {
	if ($state.exists) {
		$kind = [Enum]::Parse(
			[Microsoft.Win32.RegistryValueKind], $state.kind
		)
		$value = $state.value
		if (
			$kind -eq [Microsoft.Win32.RegistryValueKind]::Binary -or
			$kind -eq [Microsoft.Win32.RegistryValueKind]::None
		) {
			$value = [Convert]::FromBase64String($value)
		} elseif ($kind -eq [Microsoft.Win32.RegistryValueKind]::MultiString) {
			$value = [string[]] $value
		}
		$targetKey.SetValue($valueName, $value, $kind)
	} else {
		$targetKey.DeleteValue($valueName, $false)
	}
}

function Restore-DemoEnvironmentValue($state, $targetKey = $RegistryKey, $valueName = $name, $broadcast = $null) {
	Restore-EnvironmentValue $state $targetKey $valueName
	if ($null -eq $broadcast) {
		Send-EnvironmentChange
	} else {
		& $broadcast
	}
}

if (-not $dotSourced -and $Mode -eq 'Set') {
	$state = [ordered] @{ exists = ($RegistryKey.GetValueNames() -contains $name) }
	if ($state.exists) {
		$kind = $RegistryKey.GetValueKind($name)
		$value = $RegistryKey.GetValue(
			$name, $null,
			[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames
		)
		$state.kind = $kind.ToString()
		if (
			$kind -eq [Microsoft.Win32.RegistryValueKind]::Binary -or
			$kind -eq [Microsoft.Win32.RegistryValueKind]::None
		) {
			$state.value = [Convert]::ToBase64String($value)
		} elseif ($kind -eq [Microsoft.Win32.RegistryValueKind]::MultiString) {
			$state.value = @($value)
		} else {
			$state.value = $value
		}
	}
	[IO.File]::WriteAllText(
		$StateFile, ($state | ConvertTo-Json -Compress),
		[Text.UTF8Encoding]::new($false)
	)
	try {
		$RegistryKey.SetValue(
			$name, $FirstFolder, [Microsoft.Win32.RegistryValueKind]::String
		)
		Send-EnvironmentChange
	} catch {
		Restore-DemoEnvironmentValue $state
		Send-EnvironmentChange
		throw
	}
} elseif (-not $dotSourced) {
	$state = Get-Content -Raw -LiteralPath $StateFile | ConvertFrom-Json
	Restore-DemoEnvironmentValue $state
}
