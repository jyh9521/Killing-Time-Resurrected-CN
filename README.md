# 《杀戮时刻：重生》简体中文汉化

这是 Steam 版 *Killing Time: Resurrected* 的简体中文补丁。仓库里只有工具、译文和文档，不含游戏文件。

**当前版本：1.0.0。** 文本、字幕、字体和图片都已完成，并在游戏里从头到尾看过一轮。还有少数画面没有看到，清单见[测试说明](docs/TESTING.md)。

## 汉化范围

- 菜单、提示、物品、成就、收藏室说明和制作人员职务
- 收藏室里“幽灵剧本”和“阁楼设计”两份文档的全文
- 全部影片的字幕，包括 3DO 版战役
- 标题、圣器标签、地图标题、请柬、人物画像名牌、墓碑、木箱标签等图片，清单见[图片说明](docs/IMAGES.md)

语音保持英文。制作人员姓名、墓碑上的姓名和收藏室里的历史图片保留原样。

补丁不修改主程序，中文占用 English 的位置，所以语言菜单里要选 **English**。其他语言的文字不受影响，但墙面和物品贴图是各语言共用的，也会变成中文。

## 安装

只支持 Steam buildid 22631002，需要 64 位 Windows 10 或更新的版本。

1. 退出游戏，从 [Releases](https://github.com/jyh9521/Killing-Time-Resurrected-CN/releases/latest) 下载安装程序并打开。它是单个 exe 文件，不需要安装别的东西。
2. 安装程序会自己找到 Steam 里的游戏。没找到时点“更改”，选择游戏的安装目录。
3. 点“安装汉化”，完成后从 Steam 启动游戏，在语言菜单里选 **English**。

安装前会核对游戏文件，版本不符时直接停下，不写入任何内容。请留出约 300 MB 空闲空间。

安装程序没有数字签名，Windows 可能提示“已保护你的电脑”，点“更多信息”后可以继续运行。

## 还原

打开安装程序，点“恢复原版”，还原后的文件与原文件逐字节一致。游戏更新前请先还原。也可以在 Steam 里验证文件完整性，再删除游戏目录里的 `KillingTimeCN.json` 和 `KillingTimeCN-licenses.txt`。

## 从源码构建

需要 Windows、[Python](https://www.python.org/downloads/)（我用的是 3.15，其他版本没有试过），以及约 1 GB 空闲空间。

1. 在仓库目录打开 PowerShell，安装依赖：

   ```powershell
   python -m pip install -r requirements.txt
   ```

2. 准备字体和修复模型。需要的文件名和 SHA-256 在 [docs/inputs.json](docs/inputs.json)，下载地址在[技术说明](docs/TECHNICAL.md#构建材料)。字体和它们的许可文件放进同一个文件夹。
3. 生成补丁，游戏目录要用没有安装补丁的原版。修复模型载入较慢，第一次大约需要五分钟：

   ```powershell
   python -X utf8 tools/build.py --game "游戏目录" --fonts "字体目录" --model "lama_fp32.onnx 的路径"
   ```

4. 生成安装程序，结果在 `dist/`。这一步需要 Visual Studio 的 C++ 生成工具：

   ```powershell
   python -X utf8 tools/build_installer.py --version 1.0.0 --game "游戏目录" --fonts "字体目录"
   ```

不做安装程序也可以直接安装补丁，加上 `--restore` 就是还原：

```powershell
python -X utf8 tools/install.py --game "游戏目录"
```

## 参与

译文在 `locales/zh-CN/`，译名以[名词表](docs/GLOSSARY.md)为准。发现问题请在 [Issues](https://github.com/jyh9521/Killing-Time-Resurrected-CN/issues) 里写明场景，并附上截图。

运行测试：

```powershell
python -X utf8 -m unittest discover -s tests
```

## 许可

工具代码使用 [MIT 许可](LICENSE)，译文使用 [CC BY-SA 4.0](LICENSE-translations.md)。《杀戮时刻》及其素材的权利属于各自的权利人，本项目与官方无关。
