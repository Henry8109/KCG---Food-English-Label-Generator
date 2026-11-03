# KCG食品英文标签生成器

在本机浏览器中制作、编辑和打印食品英文标签，支持 Windows 和 macOS。

**免安装版直接下载：** [Windows](https://github.com/Henry8109/-/releases/latest/download/KCG-Windows-x64.zip) · [Mac（Apple 芯片）](https://github.com/Henry8109/-/releases/latest/download/KCG-Mac-AppleSilicon.zip) · [Mac（Intel 芯片）](https://github.com/Henry8109/-/releases/latest/download/KCG-Mac-Intel.zip)

登录 GitHub 后点击对应链接，完整解压并双击应用即可打开浏览器，不需要安装 Python。

- 单食品标签、组合食品标签和多张独立 Nutrition Facts。
- 100×100 mm、80×80 mm 及自定义尺寸；文字格式编辑和实时预览。
- 双语 Excel 模板、批量导入与导出、中国每 100g 营养数据换算。
- 实际尺寸 PDF 导出，内嵌字体与矢量文字；导出后显示实际文件位置。
- 本地产品资料库、回收站、30 天自动备份与恢复。

## 直接下载打开（推荐）

进入 [Releases 下载页面](https://github.com/Henry8109/-/releases/latest)，选择与你电脑对应的 ZIP：Windows-x64、Mac-AppleSilicon 或 Mac-Intel。完整解压后双击 `.exe` 或 `.app`，自动打开浏览器，无需安装 Python。发布页尚无下载文件时，说明首次自动打包仍未完成；请在仓库 Actions 查看进度。不要下载页面自动提供的 Source code ZIP 作为可运行软件。

免安装版的产品资料统一保存在桌面 `KCG食品英文标签生成器` 文件夹，更新应用保留该文件夹。Mac 未签名应用首次运行可能需要在「系统设置 → 隐私与安全性」中允许打开。

## 从源码运行

需要 Python 3.12 或更新版本。完整下载或克隆本仓库，保留 `程序` 子目录和字体图片。

macOS：

```bash
cd 程序
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
bash 启动软件.command
```

Windows（在项目目录打开命令提示符）：

```bat
cd 程序
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
启动软件-Windows.bat
```

以后直接使用根目录启动文件，在浏览器打开 <http://127.0.0.1:8765/>。网页服务只接受本机连接。首次安装依赖需要网络，配置完成后可离线使用。

## 资料保存

资料自动保存在项目文件夹下的 `产品数据`、`工作状态`、`备份`、`导出文件` 等目录。更新代码时保留这些目录；迁移电脑时复制整个软件文件夹。

仓库只包含源码、运行所需资产和说明；`.gitignore` 使用允许列表，防止将产品资料、浏览器迁移草稿、备份、导入文件、导出 PDF/Excel、日志和本机历史记录误上传。模板在网页中按当前字段动态生成。

支持通过 `FOOD_LABEL_WORKSPACE_DIR` 指定资料根目录，或通过 `FOOD_LABEL_DATA_DIR` 单独指定产品库位置。不要将资料目录配置到共享源码或他人的产品目录。

详细操作见 [使用说明](使用说明.md) 和 [程序说明](程序/README.md)。

## 开发验证

在 `程序` 目录安装 `requirements-dev.txt` 后，可以运行 `python -m unittest discover -s . -p "test_*.py"`。测试使用临时资料库；建议将工作目录覆盖到临时目录，避免测试工具接触日常使用的产品数据。`test_search.cjs` 可用 Node.js 单独运行。

软件处理标签排版和数值换算；示例数值用于功能演示，正式打印前请核对自己的原始产品资料。
