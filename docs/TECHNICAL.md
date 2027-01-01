# 技术说明

## 支持的版本

Steam 版，buildid 22631002。各文件的 SHA-256 在 [inputs.json](inputs.json)。构建和安装都会先核对，文件不同就停下，不写入。

## 文件格式

- `.kpf` 是不压缩的 zip。主程序从文件末尾找目录，用 32 位有符号偏移，所以文件要小于 2 GB，条目要少于 32768 个。
- `.tarc` 是贴图包：文件头 `TARC`、版本 2、数量、数据起点，之后是每张贴图 96 字节的条目。格式 16 是 BC3，格式 1 是 RGBA8。需要汉化的贴图都是 BC3，带有数量不等的各级缩小图。
- `graphics/`、`hires/`、`textures/`、`sprites/` 里的图片在两种包里各有一份，补丁同时改两份。`gfx/` 和 `vault/` 只在 `.kpf` 里。
- 字幕按 `NAME_en.srt`、`NAME.srt` 的顺序查找，所以中文字幕以 `_en.srt` 的名字放在旁边，原字幕不动。

## 安装方式

中文文件追加在原资源包末尾，然后写一份新的目录。原内容和旧目录都还在，还原时改回贴图条目并截掉追加部分，结果与原文件逐字节一致。过程记录在游戏目录的 `KillingTimeCN.json`。

没有使用 `mods/` 目录，因为从那里加载内容会让游戏停用成就。主程序不做任何修改，所以中文占用 English 这个语言位置。

## 安装程序

`tools/build_installer.py` 把 `dist/patch` 打包成一个 exe，源码在 `src/installer/`。它只用 Windows 自带的组件，运行库和 zlib 都编译在里面。

- 安装包只存中文文件与原文件的差异，安装时从玩家自己的游戏文件里取出原文件再合成。图片比较的是像素，合成后重新压缩成 PNG。构建时会逐张核对像素，并记下每个结果的 SHA-256，安装时再核对一次。
- 差异用 Windows 的 LZMS 压缩，约 4.4 MB。界面图片占剩下的大部分。
- `KillingTimeCN.json` 与 `tools/install.py` 的格式相同，多了版本号 `version` 和安装后的大小 `made`。两种方式装的补丁可以互相还原。
- 先写记录再改文件。中途断电或被关闭后，再次打开安装程序可以修复或还原。
- 没有写入权限时才请求管理员权限。

界面的图片由 `tools/draw_installer.py` 画出，没有使用游戏素材。控件位置在 `src/installer/resource.h`，窗口和绘图脚本共用。

## 菜单换行

菜单引擎只在空格和换行符处换行。收藏室的长说明在构建时按栏宽排好行，标点不会落在行首。三条比对话框宽的提示在第一个分句后加了空格，引擎会在那里换行。

不要用 `word-break: break-word` 解决换行。游戏内置的 RmlUi 6.0 有一个缺陷：可用宽度不足一个汉字时，断词函数会原地循环，游戏就此失去响应。早期补丁给收藏室说明加过这条样式，点击收藏室后会卡死。上游在 [#753](https://github.com/mikke89/RmlUi/issues/753) 记录并修正了同一段代码。

## 收藏室文档

“幽灵剧本”和“阁楼设计”是 `vault/` 里的两份 HTML。译文在 `documents.tsv`，按原文行号逐行对应，表里只存原文的 SHA-256。场景编号和角色名由 `literals.tsv` 的 `document` 组拼成。

构建时保留原文的标签和空行，只替换文字，再按 1080 dp 的栏宽排好行，16:10 的屏幕也放得下。原文的斜体标签去掉了，因为斜体字体没有中文。

文档使用可变字体 Open Sans。并入的中文字形带有字重变化数据，台词和批注会比舞台说明更粗。

## 字体

中文字形并入游戏原有字体，原有拉丁字形不变。`Limelight` 是保留字体名，合并后的版本改名为 `KT Marquee CN`。

| 游戏字体 | 中文字形来源 |
|---|---|
| Grana Padano、Grace | 霞鹜漫黑 |
| Ovo | Noto Serif SC 600 |
| Limelight | Noto Serif SC 900 |
| Roboto Mono Bold | Noto Sans SC 700 |
| Open Sans | Noto Sans SC 400，粗体随字重变化到 600 和 800 |

影片字幕固定使用 `Common.kpf` 里的 Roboto Mono Bold，菜单字体对它不起作用。这个字体缺字时画面上什么也不显示。

图片的做法见 [IMAGES.md](IMAGES.md)。

## 构建材料

| 文件 | 来源 | 许可 |
|---|---|---|
| `LXGWMarkerGothic-Regular.ttf` | [霞鹜漫黑](https://github.com/lxgw/LxgwMarkerGothic) | OFL 1.1 |
| `NotoSerifSC-VF.ttf`、`NotoSansSC-VF.ttf` | [Noto CJK](https://github.com/notofonts/noto-cjk) | OFL 1.1 |
| `MaShanZheng-Regular.ttf` | [马善政毛笔楷书](https://github.com/google/fonts/tree/main/ofl/mashanzheng) | OFL 1.1 |
| `ZCOOLQingKeHuangYou-Regular.ttf` | [站酷庆科黄油体](https://github.com/google/fonts/tree/main/ofl/zcoolqingkehuangyou) | OFL 1.1 |
| `FusionPixel-12px.woff` | [缝合像素字体](https://github.com/TakWolf/fusion-pixel-font) | OFL 1.1 |
| [zlib 1.4](https://github.com/madler/zlib)，构建安装程序时自动下载 | 同左 | zlib |
| `lama_fp32.onnx` | [LaMa ONNX](https://huggingface.co/Carve/LaMa-ONNX) | Apache 2.0 |

安装程序会附上各字体的许可全文，需要的文件名写在 `tools/build_installer.py` 的 `licenses` 里。

字体版本以 [inputs.json](inputs.json) 里的 SHA-256 为准。
