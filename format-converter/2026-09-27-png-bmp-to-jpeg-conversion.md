# PNG/BMP 转 JPEG + JPEG 压缩工具

## 任务说明

递归处理指定文件夹（含所有子文件夹）内的图片，目标是在保持合理画质的
前提下减小体积：

1. **转换（convert）**：PNG 和 BMP 图片转为 JPEG。转换成功并校验通过后，
   删除原始 PNG/BMP 文件，只保留 JPEG。
2. **压缩（recompress）**（2026-11-29 新增）：已有的 JPEG（`.jpg` /
   `.jpeg`）重新以较低质量编码；只有新文件校验通过且体积明显变小时才
   替换原文件，否则原文件保持不动。

JPEG 保存质量默认 **70**（原为固定 90），可用 `--quality` 调整。

## 环境搭建

```
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

当前 venv 为 macOS 版（`venv/bin/`，Python 3.14.8，Pillow 13.0.0，pip 26.3；2026-11-29 升级并重跑全部测试场景通过），已创建
并验证，无需重复执行，除非 venv 被删除。

### 关于 pip 源

公司内部 Artifactory 源（`usw2p-edge.packages.broadcom.net`）不连 VPN 时
DNS 无法解析。若遇到此问题，可在 venv 内创建 `venv/pip.conf`（仅作用于本
venv，不影响全局 pip 配置）改用公网 PyPI：

```
[global]
index-url = https://pypi.org/simple
```

## 使用方法

```
source venv/bin/activate
python convert_to_jpeg.py <目标文件夹路径> [选项]
```

| 选项 | 默认值 | 说明 |
|---|---|---|
| `--quality N` | 70 | JPEG 质量（1–95） |
| `--min-saving P` | 10 | 已有 JPEG 至少缩小 P% 才替换，否则保留原文件 |
| `--mode all\|convert\|recompress` | all | all：两者都做；convert：只转 PNG/BMP；recompress：只压缩已有 JPEG |
| `--dry-run` | 关 | 只在内存中编码并报告结果，不写入、不替换、不删除任何文件 |

### 快捷脚本：只转 PNG/BMP，quality 70

```
./convert_png_bmp.sh <目标文件夹路径> [--dry-run] [--quality N]
```

自动激活 venv，等同于 `--mode convert --quality 70`，已有 JPEG 不动；
可从任意目录调用，额外参数原样传给 `convert_to_jpeg.py`（后写的
`--quality` 覆盖默认 70）。

建议对重要文件夹先跑一次 `--dry-run` 看清单和预计节省空间，再正式执行。

扩展名匹配大小写不敏感（统一小写 + 去空格后比较）。

## 处理规则

### 通用

1. 编码参数：`quality=<N>`、`optimize=True`、`progressive=True`
   （后两项在不损失画质的前提下进一步减小体积）。
2. 保留 EXIF（拍摄时间、相机、方向等）和 ICC 色彩配置；文件修改时间
   （mtime）复制自原文件。
3. 颜色模式：RGB / L（灰度）/ CMYK 原样保存；带透明通道（RGBA / LA /
   带透明的 P）**铺白底**后转 RGB；16 位灰度按比例缩到 8 位（不截断）；
   其他模式转 RGB。

### 转换 PNG/BMP

1. 文件名不变，扩展名改为 `.jpg`。
2. 写入后立即从磁盘重新打开校验（verify + 完整解码），通过后才删除原始
   PNG/BMP；校验失败则删除刚生成的坏 JPEG、保留原图，标记 FAILED。
3. 若同名 `.jpg` 已存在，跳过（不覆盖），标记 SKIPPED，原文件保留。

### 压缩已有 JPEG

1. 先在内存中以目标质量重新编码并校验。
2. 节省比例 < `--min-saving`（默认 10%）时不动原文件，标记 KEPT。
   这同时防止对已经是低质量的 JPEG 反复压缩造成画质累积损失
   （重新编码低质量 JPEG 往往反而变大）。
3. 满足条件时先写入同目录临时文件 `<原文件名>.recompress-tmp.jpg`，
   从磁盘校验通过后用原子替换（`os.replace`）覆盖原文件；任何一步失败
   都删除临时文件、保留原文件，标记 FAILED。
4. 若发现遗留的临时文件（上次运行被中断），该图片跳过并提示人工检查。
5. 文件名和扩展名保持不变（`.jpeg` 仍为 `.jpeg`）。

## 输出说明

逐个打印处理结果：CONVERTED / SHRUNK / KEPT / SKIPPED / FAILED
（dry-run 时为 WOULD CONVERT / WOULD SHRINK）。末尾汇总各类数量，以及
被改动文件的总体积变化（MB，保留两位小数）。有 FAILED 时退出码为 2。

## 测试记录

### 2026-09-27（quality=90 版本）

| 场景 | 结果 |
|---|---|
| 普通 PNG（顶层文件夹） | 转换成功，原文件删除 |
| 带透明通道的 PNG（子文件夹） | 转换成功 |
| 调色板模式（P）PNG | 转换成功 |
| 普通 BMP | 转换成功，原文件删除 |
| 目标 `.jpg` 已存在（同名冲突） | 跳过，原 PNG 保留未删除 |

### 2026-11-29（quality=70 + 压缩版本，临时测试文件夹）

| 场景 | 结果 |
|---|---|
| `--dry-run` | 报告完整清单，磁盘文件无任何变化 |
| quality=95 的 JPEG（带 EXIF，mtime=2020） | 191.5 KB → 72.58 KB（-62.1%）；EXIF 和 mtime 保留 |
| quality=50 的 `.JPEG`（子文件夹） | 重新编码反而 +9.37%，KEPT，原文件未动 |
| 半透明 RGBA PNG | 铺白底转换，黑色 50% 透明 → (127,127,127) |
| 16 位灰度 PNG | 按比例转 8 位，未截断为全白 |
| BMP 1406 KB | → 75 KB |
| `.png` 与同名 `.jpg` 共存 | `.jpg` 被压缩，`.png` SKIPPED 保留 |
| 损坏的 `.jpg` | FAILED，原文件保留 |
| 再次运行同一文件夹 | 全部 KEPT，无重复压缩 |

## 已知限制

- 不支持 TIFF、WebP、HEIC 等其他格式；如需支持，需扩展
  `CONVERT_EXTENSIONS`。
- 线条图 / 截图 / 大面积纯色的 PNG 转成 JPEG 后可能反而变大（测试中
  41 KB PNG → 75 KB JPEG），且文字边缘会有压缩噪点；转换步骤目前不做
  体积比较，这类文件夹可用 `--mode recompress` 只压缩已有 JPEG。
- 不缩小分辨率，只降低编码质量。
- 压缩后的 JPEG 会覆盖原文件（原文件不另存备份），执行前请确认已有备份
  或先用 `--dry-run` 检查。
