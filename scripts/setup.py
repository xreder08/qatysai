"""Local setup: models, credentials and LAN TLS. Never installs a trusted root."""
from pathlib import Path
import argparse, hashlib, ipaddress, json, secrets, shutil, subprocess, urllib.request, zipfile

ROOT = Path(__file__).resolve().parents[1]

def models(name):
    if name == 'adaface_ir50_webface4m':
        models('buffalo_l')
        from setup_adaface import setup
        setup()
        return
    directory = ROOT / 'data' / 'models' / name
    wanted = ['det_10g.onnx', 'w600k_r50.onnx'] if name == 'buffalo_l' else ['scrfd_10g_bnkps.onnx', 'glintr100.onnx']
    if all((directory / n).is_file() for n in wanted):
        print('Model files already present:', name)
        return
    directory.mkdir(parents=True, exist_ok=True)
    archive = ROOT / 'data' / (name + '.zip')
    url = f'https://github.com/deepinsight/insightface/releases/download/v0.7/{name}.zip'
    print('Downloading official model:', name, flush=True)
    urllib.request.urlretrieve(url, archive)
    with zipfile.ZipFile(archive) as pack:
        for filename in wanted:
            matches = [n for n in pack.namelist() if Path(n).name == filename]
            if len(matches) != 1:
                raise RuntimeError('Required model missing from archive: ' + filename)
            with pack.open(matches[0]) as source, (directory / filename).open('wb') as target:
                shutil.copyfileobj(source, target)
    manifest = {'source': url, 'license': 'Non-commercial research only; model license differs from MIT library',
                'sha256': {f: hashlib.sha256((directory / f).read_bytes()).hexdigest() for f in wanted}}
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    archive.unlink()
    print('Model prepared:', name, flush=True)

def certificates(addresses):
    for address in addresses:
        ipaddress.ip_address(address)
    subprocess.run(['pwsh','-NoProfile','-File',str(ROOT/'scripts'/'setup-tls.ps1'),'-Addresses',';'.join(addresses)],check=True)

def environment(addresses):
    target = ROOT / '.env'
    if not target.exists():
        content = (ROOT / '.env.example').read_text(encoding='utf-8')
        target.write_text(content.replace('ADMIN_PASSWORD=\n', 'ADMIN_PASSWORD=' + secrets.token_urlsafe(18) + '\n'), encoding='utf-8')
        print('Admin password generated in local .env; not printed.')
    if addresses:
        content=target.read_text(encoding='utf-8')
        lines=[line for line in content.splitlines() if not line.startswith('PHONE_HOST=')]
        target.write_text('\n'.join(lines)+'\nPHONE_HOST='+addresses[0]+'\n',encoding='utf-8')

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--ip', action='append', default=[])
    p.add_argument('--model', choices=['buffalo_l', 'antelopev2', 'adaface_ir50_webface4m'], default='buffalo_l')
    p.add_argument('--skip-model', action='store_true')
    args = p.parse_args()
    environment(args.ip)
    certificates(args.ip)
    if not args.skip_model:
        models(args.model)
