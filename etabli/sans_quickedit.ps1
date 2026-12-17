# Lancé par Établi avec la commande du modèle : coupe la sélection à la souris (QuickEdit) de la console.
# Un clic dans cette fenêtre (ou un programme d'auto-clic) mettait en pause toute écriture console :
# llama-server restait figé en pleine requête (plus de log, slot jamais libéré) jusqu'à Entrée, Échap ou Ctrl+C.
# -Duree N : réapplique pendant N secondes (sous cmd, la console remet son mode après chaque programme lancé).
param([int]$Duree = 0)
try {
  Add-Type -Namespace Win -Name Con -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n); [DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m); [DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);'
  $h = [Win.Con]::GetStdHandle(-10)
  $fin = (Get-Date).AddSeconds($Duree)
  do {
    $m = [uint32]0
    if ([Win.Con]::GetConsoleMode($h, [ref]$m) -and ($m -band 0x40)) {
      [void][Win.Con]::SetConsoleMode($h, (($m -band (-bnot 0x40)) -bor 0x80))
    }
    if ($Duree -gt 0) { Start-Sleep -Milliseconds 700 }
  } while ((Get-Date) -lt $fin)
} catch {}
