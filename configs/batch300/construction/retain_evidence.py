"""Keep compact construction evidence beside the frozen batch."""
import gzip
import shutil
from pathlib import Path
from assemble import BUILD, CONFIG, DOCS, STAGE, load, save

def compressed(source, dest):
    with source.open('rb') as inp, dest.open('wb') as out:
        with gzip.GzipFile(fileobj=out,mode='wb',mtime=0,filename='') as gz:
            shutil.copyfileobj(inp,gz)

def main():
    calibration = CONFIG/'calibration'
    calibration.mkdir(exist_ok=True)
    for p in (BUILD/'calibration').iterdir():
        if p.is_file():
            shutil.copy2(p,calibration/p.name)
    note=calibration/'训练锚校准.md'
    note.write_text(note.read_text().replace('[静态试筛记录](../../static-pilot/试筛记录.md)','[试筛记录](static-pilot.md)'))
    shutil.copy2(BUILD.parent/'static-pilot/试筛记录.md',calibration/'static-pilot.md')
    shutil.copy2(BUILD.parent/'static-pilot/reviews.json',calibration/'reviews.json')
    storage=CONFIG/'construction'
    storage.mkdir(exist_ok=True)
    shutil.copy2(BUILD/'taxonomy-extension.json',CONFIG/'taxonomy.json')
    for p in BUILD.glob('*.py'):
        shutil.copy2(p,storage/p.name)
    for name in ('allocation-input.json','review-exclusions.json'):
        shutil.copy2(BUILD/name,storage/name)
    for name in ('smith-review.json','taxonomy-map.json'):
        compressed(BUILD/name,storage/(name+'.gz'))
    for name in ('smith-validation.json','smith-selection.json','denovo-index.json','smith-index.json','denovo-validation.json'):
        src=STAGE/name
        if src.is_file():
            compressed(src,storage/(name+'.gz'))
    dest=storage/'denovo'
    dest.mkdir(exist_ok=True)
    for src in (BUILD/'construction/denovo').iterdir():
        if not src.is_file():
            continue
        if src.stat().st_size > 45000:
            compressed(src,dest/(src.name+'.gz'))
        else:
            shutil.copy2(src,dest/src.name)
    (storage/'README.md').write_text('''# 构造与复核入口

本目录保留构造时使用的版本、数据行定位、逐题评审、筛选台账及源适配脚本。较大的中间索引以 gzip 保存。Python 工具按原构造工作目录布局归档，其中若干默认路径指向已清理的临时缓存；复现构造时须重新取得相同指纹的上游行及 Git/OCI 元数据。

检查已安装题库请在项目根使用 Harbor 0.26.0 的 Python 运行以下只读命令。它核对旧百题指纹、逐题配置与独立 verifier 的解析路径、镜像 digest、脚本语法和冻结文件哈希，无需启动 Docker。

```sh
~/.local/share/uv/tools/harbor/bin/python configs/batch300/construction/verify_release.py .
```

新增题均引用锁定的 Linux/amd64 镜像。SWE-smith 的初次镜像构建需要取得锁定 Git 对象；DeNovoSWE 需要按锁定 digest 取得相应基础镜像。未来按题按需取得即可。本版没有离线分发这些镜像或 SWE-smith 的整个仓库。静态检查完成不代表正负控制已通过。
''')
if __name__=='__main__':
    main()
