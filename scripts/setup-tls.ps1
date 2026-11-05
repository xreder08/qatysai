param([string]$Addresses='')
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$certDir=Join-Path $taskRoot 'certs'
[IO.Directory]::CreateDirectory($certDir) | Out-Null
$hash=[Security.Cryptography.HashAlgorithmName]::SHA256
$padding=[Security.Cryptography.RSASignaturePadding]::Pkcs1
$start=[DateTimeOffset]::UtcNow.AddMinutes(-5)
$caPath=Join-Path $certDir 'local-ca.pem'
$caKeyPath=Join-Path $certDir 'local-ca-key.pem'
if(Test-Path -LiteralPath $caKeyPath){
    $ca=[Security.Cryptography.X509Certificates.X509Certificate2]::CreateFromPemFile($caPath,$caKeyPath)
}else{
    $caKey=[Security.Cryptography.RSA]::Create(3072)
    $request=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=QatysAI local development CA',$caKey,$hash,$padding)
    $request.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true,$true,0,$true))
    $usage=[Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign -bor [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::CrlSign
    $request.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new($usage,$true))
    $ca=$request.CreateSelfSigned($start,$start.AddDays(365))
    [IO.File]::WriteAllText($caPath,$ca.ExportCertificatePem())
    [IO.File]::WriteAllText($caKeyPath,$caKey.ExportPkcs8PrivateKeyPem())
    [IO.File]::WriteAllBytes((Join-Path $certDir 'ai-camera-local-ca.cer'),$ca.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert))
}
[IO.File]::WriteAllBytes((Join-Path $certDir 'qatysai-local-ca.cer'),$ca.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert))
$serverKey=[Security.Cryptography.RSA]::Create(2048)
$serverReq=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=localhost',$serverKey,$hash,$padding)
$san=[Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
$san.AddDnsName('localhost');$san.AddIpAddress([Net.IPAddress]::Parse('127.0.0.1'))
foreach($address in $Addresses.Split(';',[StringSplitOptions]::RemoveEmptyEntries)){$san.AddIpAddress([Net.IPAddress]::Parse($address))}
$serverReq.CertificateExtensions.Add($san.Build())
$serverReq.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false,$false,0,$true))
$oids=[Security.Cryptography.OidCollection]::new();$oids.Add([Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1')) | Out-Null
$serverReq.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($oids,$false))
$serial=[Security.Cryptography.RandomNumberGenerator]::GetBytes(16)
$serverCert=$serverReq.Create($ca,$start,$start.AddDays(90),$serial)
[IO.File]::WriteAllText((Join-Path $certDir 'server.pem'),$serverCert.ExportCertificatePem())
[IO.File]::WriteAllText((Join-Path $certDir 'server-key.pem'),$serverKey.ExportPkcs8PrivateKeyPem())
Write-Output 'TLS certificates generated. No trusted root installed automatically.'
