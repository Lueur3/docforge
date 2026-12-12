param([string]$Root='C:\DocForgeInput\mirror')
$ErrorActionPreference='Stop'
$Root=[IO.Path]::GetFullPath($Root)
$listener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,8809)
$listener.Start()
try {
 while($true){
  $client=$listener.AcceptTcpClient();$stream=$client.GetStream();$stream.ReadTimeout=30000
  try {
   $reader=[IO.StreamReader]::new($stream,[Text.Encoding]::ASCII)
   $request=$reader.ReadLine(); if(!$request){continue}
   while($reader.ReadLine()){}
   $relative=[Uri]::UnescapeDataString(($request.Split(' ')[1]).TrimStart('/')).Replace('/','\')
   $file=[IO.Path]::GetFullPath((Join-Path $Root $relative))
   if(!$file.StartsWith($Root+'\',[StringComparison]::OrdinalIgnoreCase) -or !(Test-Path -LiteralPath $file -PathType Leaf)){throw 'Invalid mirror request'}
   $length=(Get-Item -LiteralPath $file).Length
   $header=[Text.Encoding]::ASCII.GetBytes("HTTP/1.1 200 OK`r`nContent-Length: $length`r`nConnection: close`r`nContent-Type: application/zip`r`n`r`n")
   $stream.Write($header,0,$header.Length)
   $input=[IO.File]::OpenRead($file)
   try {$input.CopyTo($stream)}finally{$input.Dispose()}
   Add-Content C:/B09Results/mirror-requests.log $relative
  }catch{Add-Content C:/B09Results/mirror-errors.log ($_|Out-String)}finally{$stream.Dispose();$client.Close()}
 }
}finally{$listener.Stop()}
