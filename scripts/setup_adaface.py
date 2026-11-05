"""Download official AdaFace IR50/WebFace4M; export and verify local ONNX.

No camera, images, credentials or application database are accessed.
PyTorch is used only during this setup. Runtime stays ONNX Runtime CPU/GPU.
"""
from pathlib import Path
import hashlib, importlib.util, json, urllib.request
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
MODEL='adaface_ir50_webface4m'
REPO='https://github.com/mk-minchul/AdaFace'
SOURCE_REVISION='c60eaa786a42c03444f3df7096dbaf9d57ae010d'
HF_REPO='minchul/cvlface_adaface_ir50_webface4m'
HF_REVISION='60a65befbcf7e19284c4f3ac730f56867ed29594'
WEIGHTS=f'https://huggingface.co/{HF_REPO}/resolve/{HF_REVISION}/model.safetensors'
WEIGHTS_SHA256='da82e6e1dbe98ce23afb78283b858ad65e32484a2bac82e9adae298d04ff845d'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def setup():
    import torch, onnxruntime as ort
    from safetensors.torch import load_file
    folder=ROOT/'data'/'models'/MODEL
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/'adaface.onnx'
    if target.exists() and (folder/'manifest.json').exists():
        manifest=json.loads((folder/'manifest.json').read_text())
        if manifest.get('sha256',{}).get('adaface.onnx')==sha(target):
            print('Verified AdaFace ONNX already installed.',flush=True);return
    source=folder/'source';source.mkdir(exist_ok=True)
    revision=SOURCE_REVISION
    for file in ('net.py','LICENSE'):
        urllib.request.urlretrieve(f'https://raw.githubusercontent.com/mk-minchul/AdaFace/{revision}/{file}',source/file)
    checkpoint=folder/'model.safetensors'
    if not checkpoint.exists():
        print('Downloading official AdaFace IR50/WebFace4M checkpoint...',flush=True)
        partial=checkpoint.with_suffix('.download')
        urllib.request.urlretrieve(WEIGHTS,partial)
        if sha(partial)!=WEIGHTS_SHA256:raise RuntimeError('Official weights checksum mismatch')
        partial.replace(checkpoint)
    if sha(checkpoint)!=WEIGHTS_SHA256:raise RuntimeError('Official weights checksum mismatch')
    torch.set_num_threads(4)
    spec=importlib.util.spec_from_file_location('official_adaface_net',source/'net.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    model=module.build_model('ir_50')
    # Author's CVLFace release is RGB (model.yaml), unlike the older BGR GDrive
    # checkpoint. Safetensors avoids pickle execution; strict loading checks IR50.
    state=load_file(str(checkpoint),device='cpu')
    prefix='model.net.'
    model.load_state_dict({key[len(prefix):]:value for key,value in state.items() if key.startswith(prefix)},strict=True)
    model.eval()
    torch.manual_seed(7);sample=torch.randn(1,3,112,112)
    partial=target.with_suffix('.partial.onnx')
    print('Exporting ONNX and checking equivalence...',flush=True)
    with torch.no_grad():
        torch.onnx.export(model,sample,str(partial),input_names=['input'],output_names=['embedding','norm'],opset_version=13,do_constant_folding=True)
        expected=model(sample)[0].numpy()
    options=ort.SessionOptions();options.intra_op_num_threads=4
    runtime=ort.InferenceSession(str(partial),sess_options=options,providers=['CPUExecutionProvider'])
    actual=runtime.run(None,{'input':sample.numpy()})[0]
    if actual.shape!=(1,512) or not np.isfinite(actual).all():raise RuntimeError('Invalid ONNX embedding')
    np.testing.assert_allclose(actual,expected,rtol=2e-3,atol=2e-5)
    np.testing.assert_allclose(np.linalg.norm(actual,axis=1),1,atol=1e-5)
    partial.replace(target)
    manifest={'model':MODEL,'source':REPO,'revision':revision,'weights_source':WEIGHTS,'weights_revision':HF_REVISION,
              'channels':'RGB','normalization':'(pixel / 255 - 0.5) / 0.5','input':[1,3,112,112],
              'sha256':{'adaface.onnx':sha(target),'checkpoint':sha(checkpoint),'net.py':sha(source/'net.py')},
              'verification':{'max_absolute_error':float(np.max(np.abs(actual-expected))),'embedding_dimensions':512},
              'detector':'buffalo_l SCRFD-10GF (separate InsightFace model license)'}
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('AdaFace installed and ONNX equivalence verified.',flush=True)

if __name__=='__main__':setup()
